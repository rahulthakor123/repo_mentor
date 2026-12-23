import posixpath
import re
from collections import Counter

from repo_mentor.ingestion.loader import SourceFile
from repo_mentor.ingestion.overview import _import_graph, _top_level_names

NOISE_DIRS = {
    "tests", "test", "__tests__", "__mocks__", "alembic",
    "migrations", "versions", "docs", "examples", "venv",
    ".venv", "node_modules", "dist", "build",
}
NOISE_FILES = {"conftest.py", "__init__.py"}
JS_LANGS = {"javascript", "typescript"}
JS_EXTS = ("", ".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs")
MAX_NODES = 18

ROUTE_FASTAPI = re.compile(r"""^\s*@\w+\.(get|post|put|patch|delete)\(\s*['"]([^'"]*)['"]""")
ROUTE_FLASK = re.compile(r"""^\s*@\w+\.route\(\s*['"]([^'"]*)['"](?:\s*,\s*methods\s*=\s*\[([^\]]*)\])?""")
ROUTE_EXPRESS = re.compile(
    r"""\b(?:app|router)\.(get|post|put|patch|delete)\(\s*['"`]([^'"`]+)['"`](?:\s*,\s*(?:async\s+)?([A-Za-z_]\w*)?)?"""
)
DEF_LINE = re.compile(r"^\s*(?:async\s+)?def\s+(\w+)")
ROUTER_PREFIX = re.compile(r"""APIRouter\([^)]*?prefix\s*=\s*['"]([^'"]*)['"]""")

JS_IMPORT = re.compile(
    r"""(?:import\s+(?:[^'"]+\s+from\s+)?|export\s+[^'"]+\s+from\s+|require\()\s*['"]([^'"]+)['"]"""
)
JS_DEF_ALL = re.compile(
    r"""^(?:export\s+(?:default\s+)?)?(?:(?:async\s+)?function\s+(\w+)|class\s+(\w+)|const\s+([A-Za-z_]\w*)\s*=\s*(?:async\s*)?(?:\(|function\b))""",
    re.M,
)


def _is_noise(path: str) -> bool:
    parts = path.lower().split("/")
    name = parts[-1]
    return (
        any(p in NOISE_DIRS for p in parts[:-1])
        or name.startswith("test_")
        or name in NOISE_FILES
    )


def _is_js_noise(path: str) -> bool:
    if _is_noise(path):
        return True
    name = path.lower().split("/")[-1]
    return (
        ".test." in name
        or ".spec." in name
        or name.endswith(".config.js")
        or name.endswith(".config.cjs")
        or name.endswith(".config.mjs")
        or name.endswith(".config.ts")
        or name.endswith(".d.ts")
    )


def _js_names(f: SourceFile) -> list[str]:
    names = []
    for a, b, c in JS_DEF_ALL.findall(f.text):
        n = a or b or c
        if n and n not in names:
            names.append(n)
    return names


def find_routes(files: list[SourceFile]) -> list[dict]:
    routes = []
    for f in files:
        if f.language != "python" or _is_noise(f.path):
            continue
        pm = ROUTER_PREFIX.search(f.text)
        prefix = pm.group(1).rstrip("/") if pm else ""
        lines = f.text.splitlines()
        for i, line in enumerate(lines):
            found = None
            m = ROUTE_FASTAPI.match(line)
            if m:
                found = (m.group(1).upper(), m.group(2))
            else:
                m = ROUTE_FLASK.match(line)
                if m:
                    methods = re.findall(r"[A-Za-z]+", m.group(2) or "") or ["get"]
                    found = (",".join(x.upper() for x in methods), m.group(1))
            if not found:
                continue
            for nxt in lines[i + 1:i + 6]:      # skip stacked decorators
                d = DEF_LINE.match(nxt)
                if d:
                    routes.append({
                        "method": found[0],
                        "path": (prefix + found[1]) or "(router root)",
                        "func": d.group(1),
                        "file": f.path,
                    })
                    break
    return routes


def find_js_routes(files: list[SourceFile]) -> list[dict]:
    routes = []
    for f in files:
        if f.language not in JS_LANGS or _is_js_noise(f.path):
            continue
        for method, path, handler in ROUTE_EXPRESS.findall(f.text):
            func = handler if handler and handler not in ("req", "res", "next", "async") else "(handler)"
            routes.append({
                "method": method.upper(),
                "path": path,
                "func": func,
                "file": f.path,
            })
    return routes


def _resolve_js_import(src_path: str, spec: str, path_set: set[str]) -> str | None:
    if spec.startswith("."):
        base_dir = posixpath.dirname(src_path)
        target = posixpath.normpath(posixpath.join(base_dir, spec))
    elif spec.startswith("@/") and "/src/" in src_path:
        proj_src = src_path.split("/src/", 1)[0] + "/src"
        target = posixpath.normpath(posixpath.join(proj_src, spec[2:]))
    elif spec.startswith("@/") and src_path.startswith("src/"):
        target = posixpath.normpath(posixpath.join("src", spec[2:]))
    else:
        return None

    for ext in JS_EXTS:
        cand = target + ext
        if cand in path_set:
            return cand
    for ext in JS_EXTS[1:]:
        cand = posixpath.join(target, "index" + ext)
        if cand in path_set:
            return cand
    return None


def _js_import_graph(files: list[SourceFile]) -> dict[str, list[str]]:
    path_set = {f.path for f in files if f.language in JS_LANGS}
    graph: dict[str, list[str]] = {}
    for f in files:
        if f.language not in JS_LANGS or _is_js_noise(f.path):
            continue
        found: list[str] = []
        for spec in JS_IMPORT.findall(f.text):
            resolved = _resolve_js_import(f.path, spec, path_set)
            if resolved and resolved != f.path and resolved not in found:
                found.append(resolved)
        graph[f.path] = found
    return graph


def _build_from_graph(
    by_path: dict[str, SourceFile],
    sources: list[str],
    graph: dict[str, list[str]],
    routes: list[dict],
    names_fn,
    language: str,
) -> dict:
    allowed = set(sources)
    out = {p: [t for t in graph.get(p, []) if t in allowed] for p in sources}
    imported_by: Counter = Counter()
    for targets in out.values():
        imported_by.update(targets)

    defs: dict[str, list[str]] = {}
    for p in sources:
        for name in names_fn(by_path[p]):
            defs.setdefault(name, []).append(p)

    ranked = sorted(sources, key=lambda p: (-(imported_by[p] + len(out[p])), p))
    chosen = sorted(ranked[:MAX_NODES])
    keep = set(chosen)
    return {
        "language": language,
        "nodes": [{
            "path": p,
            "names": names_fn(by_path[p])[:12],
            "imported_by": imported_by[p],
            "head": by_path[p].text[:1500],
        } for p in chosen],
        "edges": [(s, t) for s in chosen for t in out[s] if t in keep],
        "routes": routes,
        "total": len(sources),
        "defs": defs,
        "imported_by": dict(imported_by),
    }


def build_architecture(files: list[SourceFile]) -> dict:
    by_path = {f.path: f for f in files}
    py = [f.path for f in files if f.language == "python" and not _is_noise(f.path)]
    if py:
        return _build_from_graph(
            by_path, py, _import_graph(files), find_routes(files), _top_level_names, "python"
        )

    js = [f.path for f in files if f.language in JS_LANGS and not _is_js_noise(f.path)]
    if js:
        return _build_from_graph(
            by_path, js, _js_import_graph(files), find_js_routes(files), _js_names, "javascript"
        )

    return {
        "language": "unknown",
        "nodes": [],
        "edges": [],
        "routes": [],
        "total": 0,
        "defs": {},
        "imported_by": {},
    }


def _reduce(nodes: list[str], edges: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """Hide an arrow A->C when A already reaches C through another file (A->B->C)."""
    out: dict[str, set[str]] = {n: set() for n in nodes}
    for s, t in edges:
        out[s].add(t)

    def reaches(start, goal, skip_edge):
        seen, stack = set(), [start]
        while stack:
            cur = stack.pop()
            for nxt in out[cur]:
                if (cur, nxt) == skip_edge or nxt in seen:
                    continue
                if nxt == goal:
                    return True
                seen.add(nxt)
                stack.append(nxt)
        return False

    kept = []
    for s, t in edges:
        in_cycle = reaches(t, s, None)          # never hide an arrow that is part of a cycle
        if not in_cycle and reaches(s, t, (s, t)):
            continue
        kept.append((s, t))
    return kept


def visible_edges(arch: dict) -> list[tuple[str, str]]:
    return _reduce([n["path"] for n in arch["nodes"]], arch["edges"])


def _labels(paths: list[str]) -> dict[str, str]:
    short = {p: "/".join(p.split("/")[-2:]) for p in paths}
    counts = Counter(short.values())
    result = {}
    for p in paths:
        lbl = short[p] if counts[short[p]] == 1 else "/".join(p.split("/")[-3:])
        if counts[short[p]] > 1 and sum(1 for q in paths if "/".join(q.split("/")[-3:]) == lbl) > 1:
            lbl = p
        result[p] = lbl.replace('"', "'")
    return result


def to_mermaid(arch: dict) -> str:
    paths = [n["path"] for n in arch["nodes"]]
    ids = {p: f"n{i}" for i, p in enumerate(paths)}
    labels = _labels(paths)
    lines = ["flowchart TD"]
    for p in paths:
        lines.append(f'  {ids[p]}["{labels[p]}"]')
    for s, t in visible_edges(arch):
        lines.append(f"  {ids[s]} --> {ids[t]}")
    return "\n".join(lines)
