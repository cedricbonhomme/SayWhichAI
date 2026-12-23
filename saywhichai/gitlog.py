"""Read the commits of a project from a git clone."""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path

from .config import Project

_FIELD = "\x1f"
_RECORD = "\x1e"
_FORMAT = _FIELD.join(["%H", "%aN", "%aE", "%aI", "%B"]) + _RECORD


@dataclass(frozen=True)
class Commit:
    sha: str
    author_name: str
    author_email: str
    date: str  # ISO 8601, in the author's own time zone
    message: str


def _git(*args: str, cwd: Path | None = None) -> str:
    result = subprocess.run(
        ["git", *args], cwd=cwd, check=True, capture_output=True, text=True, errors="replace"
    )
    return result.stdout


def mirror(project: Project, cache: Path) -> Path:
    """Clone the project (history only, no file content) or refresh the clone."""
    path = cache / f"{project.slug}.git"
    if path.exists():
        _git("fetch", "--quiet", "--prune", "--filter=blob:none", "origin", cwd=path)
        # A fetch leaves HEAD on the branch that was the default one when the project
        # was cloned: follow the project when it changes its default branch.
        for line in _git("ls-remote", "--symref", "origin", "HEAD", cwd=path).splitlines():
            if line.startswith("ref: "):
                _git("symbolic-ref", "HEAD", line.removeprefix("ref: ").split("\t")[0], cwd=path)
    else:
        cache.mkdir(parents=True, exist_ok=True)
        _git("clone", "--quiet", "--bare", "--filter=blob:none", f"{project.url}.git", str(path))
        # A bare clone does not track its remote: make later fetches update the branches.
        _git("config", "remote.origin.fetch", "+refs/heads/*:refs/heads/*", cwd=path)
    return path


def default_branch(repository: Path) -> str:
    for ref in ("refs/remotes/origin/HEAD", "HEAD"):
        try:
            return _git("symbolic-ref", "--short", ref, cwd=repository).strip()
        except subprocess.CalledProcessError:
            continue
    return "HEAD"


def read_file(repository: Path, path: str, branch: str = "", limit: int = 512 * 1024) -> bytes:
    """A file of the repository as it is on the branch, or nothing when it is absent or too big."""
    branch = branch or default_branch(repository)
    result = subprocess.run(["git", "show", f"{branch}:{path}"], cwd=repository, capture_output=True)
    if result.returncode != 0 or len(result.stdout) > limit:
        return b""
    return result.stdout


def read_commits(repository: Path, branch: str = "") -> list[Commit]:
    """The non-merge commits reachable from the branch, oldest first."""
    ref = branch or default_branch(repository)
    output = _git(
        "log", "--no-merges", "--reverse", f"--format={_FORMAT}", ref, "--", cwd=repository
    )
    commits = []
    for record in output.split(_RECORD):
        record = record.lstrip("\n")
        if not record:
            continue
        sha, name, email, date, message = record.split(_FIELD, 4)
        commits.append(Commit(sha, name, email, date, message))
    return commits


@dataclass(frozen=True)
class Release:
    name: str  # the tag
    date: str  # the day the tag was made; the day of its commit for a tag that has no date of its own
    commits: frozenset[str]  # the non-merge commits no earlier release holds


def read_releases(repository: Path, branch: str = "") -> list[Release]:
    """The tags of the branch, oldest first, each with the commits it is the first to hold."""
    ref = branch or default_branch(repository)
    output = _git(
        "for-each-ref", f"--merged={ref}", "--sort=creatordate",
        f"--format=%(refname){_FIELD}%(creatordate:short)", "refs/tags", cwd=repository,
    )
    releases = []
    earlier: list[str] = []
    for line in output.splitlines():
        tag, _, date = line.partition(_FIELD)
        result = subprocess.run(
            ["git", "rev-list", "--no-merges", "--stdin"], cwd=repository, check=True,
            capture_output=True, text=True, input="\n".join([tag, "--not", *earlier]) + "\n",
        )
        releases.append(Release(tag.removeprefix("refs/tags/"), date, frozenset(result.stdout.split())))
        earlier.append(tag)
    return releases


def read_changes(repository: Path, branch: str = "") -> dict[str, list[tuple[str, str]]]:
    """The files each non-merge commit adds (A), changes (M) or deletes (D).

    Comparing trees needs no file content, so a clone without it is enough.
    """
    ref = branch or default_branch(repository)
    output = _git(
        "-c", "core.quotePath=false", "log", "--no-merges", "--no-renames", "--name-status",
        f"--format={_RECORD}%H", ref, "--", cwd=repository,
    )
    changes = {}
    for record in output.split(_RECORD)[1:]:
        sha, _, body = record.partition("\n")
        files = []
        for line in body.splitlines():
            status, tab, path = line.partition("\t")
            if tab:
                files.append(({"A": "A", "D": "D"}.get(status[:1], "M"), path))
        changes[sha.strip()] = files
    return changes
