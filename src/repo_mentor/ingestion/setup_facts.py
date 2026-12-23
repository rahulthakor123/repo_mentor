import json
import re
from dataclasses import dataclass, field

from repo_mentor.ingestion.loader import SourceFile

ENTRY_PRIORITY = ["main.py", "app.py", "run.py", "manage.py", "cli.py", "__main__.py"]
ENV_EXAMPLE_FILES = {".env.example", ".env.sample", "env.example", ".env.template"}
IGNORE_ENV = {"PATH", "HOME", "USER", "USERNAME", "PWD", "TEMP", "TMP", "NODE_ENV"}
SKIP_SUBPROJECT_DIRS = {"node_modules", ".venv", "venv", "tests", "test", "__tests__", "dist", "build", "examples"}
MAX_SUBPROJECTS = 12

REQ_NAME = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9_.\-]*)")
ENV_LINE = re.compile(r"^\s*([A-Z][A-Z0-9_]*)\s*=", re.M)
ENV_PY = re.compile(
    r"""os\.(?:getenv|environ\.get)\(\s*['"](\w+)['"]|os\.environ\[\s*['"](\w+)['"]\s*\]"""
)
ENV_JS = re.compile(r"""(?:process\.env|import\.meta\.env)\.([A-Z][A-Z0-9_]*)""")


@dataclass
class SetupFacts:
    language: str = "unknown"          # python / node / multi / unknown
    python_hint: str = ""
    packages: list = field(default_factory=list)
    pinned: bool = False
    install_cmd: str = ""
    entry: str = ""
    run_cmd: str = ""
    env_vars: list = field(default_factory=list)
    has_env_example: bool = False
    has_readme: bool = False
    notes: list = field(default_factory=list)
    subprojects: list = field(default_factory=list)


def parse_requirements(text: str) -> list[str]:
    pkgs = []
    for line in text.splitlines():
        line = line.split("#", 1)[0].strip()
        if not line or line.startswith(("-", "http", "git+")):
            continue
        m = REQ_NAME.match(line)
        if m:
            pkgs.append(m.group(1))
    return pkgs


def _pyproject_deps(text: str) -> list[str]:
    m = re.search(r"^dependencies\s*=\s*\[(.*?)\]", text, re.S | re.M)
    if not m:
        return []
    out = []
    for item in re.findall(r"['\"]([^'\"]+)['\"]", m.group(1)):
        n = REQ_NAME.match(item)
        if n:
            out.append(n.group(1))
    return out


def _find_entry(files: list[SourceFile]):
    py = [f for f in files if f.language == "python"]
    for name in ENTRY_PRIORITY:
        for depth in (0, 1):
            for f in py:
                if f.path.count("/") == depth and f.path.split("/")[-1] == name:
                    return f
    return None


def _python_run(path: str, text: str, packages: list[str]) -> str:
    low = text.lower()
    pk = {p.lower() for p in packages}
    module = path[:-3].replace("/", ".")
    if "streamlit" in low:
        return f"python -m streamlit run {path}"
    if "uvicorn.run(" in low:
        return f"python {path}"
    if "fastapi(" in low or ("fastapi" in pk and re.search(r"\bapp\b", text)):
        return f"python -m uvicorn {module}:app --reload"
    if "flask(" in low and "app.run(" not in low:
        return f"python -m flask --app {path} run"
    return f"python {path}"


def _env_vars(files: list[SourceFile]) -> list[str]:
    found: set[str] = set()
    for f in files:
        base = f.path.split("/")[-1].lower()
        if base in ENV_EXAMPLE_FILES or base == ".env":
            found.update(ENV_LINE.findall(f.text))
        elif f.language == "python":
            for a, b in ENV_PY.findall(f.text):
                found.add(a or b)
        elif f.language in ("javascript", "typescript"):
            found.update(ENV_JS.findall(f.text))
    return sorted(found - IGNORE_ENV)[:15]


def _relative_files(files: list[SourceFile], prefix: str) -> list[SourceFile]:
    if not prefix:
        return files
    head = prefix.rstrip("/") + "/"
    return [
        SourceFile(f.path[len(head):], f.language, f.text)
        for f in files
        if f.path.startswith(head)
    ]


def _build_node_facts(local_files: list[SourceFile], pkg_json: SourceFile) -> SetupFacts:
    facts = SetupFacts(language="node")
    facts.env_vars = _env_vars(local_files)
    facts.has_env_example = any(f.path.split("/")[-1].lower() in ENV_EXAMPLE_FILES for f in local_files)
    try:
        data = json.loads(pkg_json.text)
    except json.JSONDecodeError:
        data = {}
    deps = data.get("dependencies", {}) or {}
    facts.packages = sorted(deps)[:30]
    facts.install_cmd = "npm install"
    scripts = data.get("scripts", {}) or {}
    if "start" in scripts:
        facts.run_cmd = "npm start"
    elif "dev" in scripts:
        facts.run_cmd = "npm run dev"
    elif data.get("main"):
        facts.run_cmd = f"node {data['main']}"
    else:
        facts.notes.append("`package.json` has no `start` or `dev` script, so check the README to run it.")
    return facts


def _build_python_facts(
    local_files: list[SourceFile],
    req: SourceFile | None,
    pyp: SourceFile | None,
) -> SetupFacts:
    facts = SetupFacts(language="python")
    facts.env_vars = _env_vars(local_files)
    facts.has_env_example = any(f.path.split("/")[-1].lower() in ENV_EXAMPLE_FILES for f in local_files)
    if req:
        facts.packages = parse_requirements(req.text)
        facts.install_cmd = "python -m pip install -r requirements.txt"
        facts.pinned = any("==" in ln for ln in req.text.splitlines())
        if not facts.pinned and facts.packages:
            facts.notes.append(
                "`requirements.txt` has no pinned versions, so pip installs the newest releases. "
                "If something breaks, a newer library version may be the cause."
            )
    else:
        facts.packages = _pyproject_deps(pyp.text) if pyp else []
        facts.install_cmd = "python -m pip install -e ."

    by = {f.path.lower(): f for f in local_files}
    for name in ("runtime.txt", ".python-version"):
        if name in by and by[name].text.strip():
            facts.python_hint = by[name].text.strip().splitlines()[0]
            break
    if not facts.python_hint and pyp:
        m = re.search(r"requires-python\s*=\s*[\"']([^\"']+)[\"']", pyp.text)
        if m:
            facts.python_hint = m.group(1)

    entry = _find_entry(local_files)
    if entry:
        facts.entry = entry.path
        facts.run_cmd = _python_run(entry.path, entry.text, facts.packages)
        if "uvicorn" in facts.run_cmd:
            facts.notes.append("The run command assumes your FastAPI object is named `app`.")
    else:
        facts.notes.append(
            "I couldn't find an obvious entry point (main.py, app.py, ...). "
            "Check the learning path to see which file to run."
        )
    return facts


def _discover_subprojects(files: list[SourceFile]) -> list[str]:
    manifests = {"package.json", "requirements.txt", "pyproject.toml", "setup.py"}
    folders: set[str] = set()
    for f in files:
        parts = f.path.split("/")
        if len(parts) < 2:
            continue
        if parts[-1].lower() not in manifests:
            continue
        if any(p.lower() in SKIP_SUBPROJECT_DIRS for p in parts[:-1]):
            continue
        folders.add("/".join(parts[:-1]))
    return sorted(folders, key=lambda p: (p.count("/"), p.lower()))


def build_setup_facts(files: list[SourceFile]) -> SetupFacts:
    by = {f.path.lower(): f for f in files}
    has_readme = any("/" not in p and p.startswith("readme") for p in by)

    req, pyp, setup_py = by.get("requirements.txt"), by.get("pyproject.toml"), by.get("setup.py")
    pkg_json = by.get("package.json")

    if req or pyp or setup_py:
        facts = _build_python_facts(files, req, pyp)
    elif pkg_json:
        facts = _build_node_facts(files, pkg_json)
    else:
        sub_folders = _discover_subprojects(files)
        if not sub_folders:
            facts = SetupFacts()
            facts.env_vars = _env_vars(files)
            facts.has_env_example = any(p in ENV_EXAMPLE_FILES for p in by)
            facts.notes.append("I couldn't find `requirements.txt`, `pyproject.toml` or `package.json`.")
        else:
            facts = SetupFacts()
            all_pkgs: list[str] = []
            all_envs: list[str] = []
            langs: set[str] = set()
            for folder in sub_folders[:MAX_SUBPROJECTS]:
                local = _relative_files(files, folder)
                lby = {f.path.lower(): f for f in local}
                lreq, lpyp, lpkg = lby.get("requirements.txt"), lby.get("pyproject.toml"), lby.get("package.json")
                if lreq or lpyp or lby.get("setup.py"):
                    sf = _build_python_facts(local, lreq, lpyp)
                elif lpkg:
                    sf = _build_node_facts(local, lpkg)
                else:
                    continue
                langs.add(sf.language)
                all_pkgs.extend(sf.packages)
                all_envs.extend(sf.env_vars)
                facts.subprojects.append({
                    "path": folder,
                    "language": sf.language,
                    "install_cmd": sf.install_cmd,
                    "run_cmd": sf.run_cmd,
                    "packages": sf.packages,
                    "env_vars": sf.env_vars,
                    "has_env_example": sf.has_env_example,
                    "has_env_file": ".env" in lby,
                })
            facts.language = "multi" if len(langs) > 1 else (next(iter(langs)) if langs else "unknown")
            facts.packages = list(dict.fromkeys(all_pkgs))[:30]
            facts.env_vars = sorted(set(all_envs))[:15]
            facts.has_env_example = any(sp["has_env_example"] for sp in facts.subprojects)
            facts.install_cmd = facts.subprojects[0]["install_cmd"] if facts.subprojects else ""
            facts.run_cmd = facts.subprojects[0]["run_cmd"] if facts.subprojects else ""
            if len(sub_folders) > MAX_SUBPROJECTS:
                facts.notes.append(
                    f"Found {len(sub_folders)} subprojects; showing the first {MAX_SUBPROJECTS}."
                )
            if any(sp["has_env_file"] for sp in facts.subprojects):
                facts.notes.append(
                    "Some subprojects include a `.env` file. Review the variable names (like database URLs or ports) "
                    "and replace placeholder/local values for your own machine."
                )

    facts.has_readme = has_readme
    if not has_readme:
        facts.notes.insert(0, "This repo has no README, so these steps were worked out from the code only.")
    return facts
