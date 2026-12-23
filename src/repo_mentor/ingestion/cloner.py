import os
import re
import shutil
import tempfile
from pathlib import Path
from urllib.parse import urlparse

from git import GitCommandError, Repo

from repo_mentor.config import settings

_SAFE_SEGMENT = re.compile(r"^[A-Za-z0-9_.-]+$")
_SSH_GITHUB = re.compile(r"^git@github\.com:([^/]+)/([^/]+?)(?:\.git)?/?$", re.I)


def parse_github_url(url: str) -> tuple[str, str, str]:
    """Validate a GitHub repo URL and return (owner, repo, canonical_clone_url)."""
    raw = (url or "").strip()
    if not raw:
        raise ValueError("Please give a valid GitHub repo URL")

    m_ssh = _SSH_GITHUB.match(raw)
    if m_ssh:
        owner, repo = m_ssh.group(1), m_ssh.group(2)
    else:
        candidate = raw if "://" in raw else f"https://{raw}"
        parsed = urlparse(candidate)
        if parsed.scheme not in ("http", "https"):
            raise ValueError("Please give a valid GitHub repo URL")
        host = (parsed.hostname or "").lower()
        if host not in ("github.com", "www.github.com"):
            raise ValueError("Please give a valid GitHub repo URL")
        parts = [p for p in parsed.path.split("/") if p]
        if len(parts) < 2:
            raise ValueError("Please give a valid GitHub repo URL")
        owner, repo = parts[0], parts[1]

    if repo.lower().endswith(".git"):
        repo = repo[:-4]

    if (
        not owner
        or not repo
        or owner in (".", "..")
        or repo in (".", "..")
        or not _SAFE_SEGMENT.match(owner)
        or not _SAFE_SEGMENT.match(repo)
    ):
        raise ValueError("Please give a valid GitHub repo URL")

    return owner, repo, f"https://github.com/{owner}/{repo}.git"


def clean_github_url(url: str) -> str:
    owner, repo, _ = parse_github_url(url)
    return f"https://github.com/{owner}/{repo}"


def repo_id_from_url(url: str) -> str:
    owner, repo, _ = parse_github_url(url)
    return f"{owner}__{repo}"


def clone_repo(url: str) -> tuple[str, Path]:
    owner, repo, clone_url = parse_github_url(url)
    repo_id = f"{owner}__{repo}"
    dest = settings.repos_dir / repo_id
    if dest.exists() and any(dest.iterdir()):
        return repo_id, dest
    if dest.exists():
        shutil.rmtree(dest, ignore_errors=True)

    tmp_root = Path(tempfile.mkdtemp(dir=settings.repos_dir, prefix=f".tmp_{repo_id}_"))
    tmp_dest = tmp_root / "repo"
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
    try:
        Repo.clone_from(clone_url, tmp_dest, depth=1, env=env)
        if dest.exists() and any(dest.iterdir()):
            return repo_id, dest
        if dest.exists():
            shutil.rmtree(dest, ignore_errors=True)
        shutil.move(str(tmp_dest), str(dest))
        return repo_id, dest
    except GitCommandError as exc:
        raise RuntimeError(
            f"Could not clone {owner}/{repo}. Make sure it is a public GitHub repository."
        ) from exc
    finally:
        shutil.rmtree(tmp_root, ignore_errors=True)