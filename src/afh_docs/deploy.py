"""Publishing a built version to the gh-pages branch, in mike's layout.

The branch holds::

    versions.json        mike's format; the version selector reads it
    index.html           redirects to latest/
    0.2/  0.1/  next/    one directory per version (a minor series, or `next`)
    latest/              a full copy of the newest release (not a redirect, so
                         /latest/llms.txt is a real file)
    llms.txt  llms-full.txt  objects.inv  404.html
                         copies of latest's, where agents and other sites look
    CNAME  .nojekyll     kept

A deploy replaces one version's directory (and latest/ when it moves), rewrites
versions.json and the root files, and is one commit on top of the remote's branch,
pushed without force; if another deploy pushed first, it starts again from the new tip.

Anything else at the root is a site from before versioning: once latest/ exists, its
pages become redirects to the same path under latest/, and its other files go.
"""

from __future__ import annotations

import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

LATEST = "latest"
NEXT = "next"
ROOT_COPIES = ("llms.txt", "llms-full.txt", "objects.inv", "404.html")
KEPT = frozenset(
    {".git", "CNAME", ".nojekyll", "versions.json", "index.html", NEXT, LATEST}
) | frozenset(ROOT_COPIES)
REDIRECT_MARK = '<meta name="generator" content="afh-docs redirect">'
ATTEMPTS = 4
_RELEASE = re.compile(r"^\d+\.\d+$")


def series(tag: str) -> str | None:
    """A final release tag's minor series: 0.2.3 -> 0.2; None for pre-releases."""
    match = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", tag)
    return f"{match[1]}.{match[2]}" if match else None


def _key(version: str) -> tuple[int, ...]:
    return tuple(int(p) for p in version.split("."))


def place(
    work: Path, site: Path, version: str, *, latest: str = "if-newest", title: str = ""
) -> list[str]:
    """Put ``site`` into the checked-out branch at ``work`` as ``version``.

    Args:
        latest: "always" moves latest/ to this version; "if-newest" only when it is the
            highest release; "never" leaves it.

    Returns:
        What changed, one line each, for the commit message.
    """
    if version in (LATEST, "") or "/" in version or version.startswith("."):
        raise SystemExit(f"Not a version name: {version!r}.")
    notes = [f"{version}/ from {site}"]
    _replace_dir(site, work / version)

    versions = _read_versions(work)
    entry = next((v for v in versions if v["version"] == version), None)
    if entry is None:
        entry = {"version": version, "title": title or version, "aliases": []}
        versions.append(entry)
    elif title:
        entry["title"] = title

    releases = [v["version"] for v in versions if _RELEASE.match(v["version"])]
    newest = max(releases, key=_key) if releases else None
    move = latest == "always" or (
        latest == "if-newest" and _RELEASE.match(version) and version == newest
    )
    if move:
        for v in versions:
            v["aliases"] = [a for a in v["aliases"] if a != LATEST]
        entry["aliases"].append(LATEST)
        _replace_dir(work / version, work / LATEST)
        notes.append(f"latest/ is {version}")

    holder = next((v["version"] for v in versions if LATEST in v["aliases"]), None)
    versions.sort(key=_order)
    (work / "versions.json").write_text(json.dumps(versions, indent=2) + "\n")
    if holder is not None:
        for name in ROOT_COPIES:
            source = work / LATEST / name
            if source.exists():
                shutil.copy2(source, work / name)
        (work / "index.html").write_text(_redirect(f"{LATEST}/"))
        notes.extend(_retire_legacy(work, {v["version"] for v in versions}))
    elif not (work / "index.html").exists():
        (work / "index.html").write_text(_redirect(f"{version}/"))
    (work / ".nojekyll").touch()  # serve files whose names start with _ as they are
    return notes


def _order(entry: dict[str, Any]) -> tuple[int, tuple[int, ...], str]:
    version = entry["version"]
    if version == NEXT:
        return (0, (), "")
    if _RELEASE.match(version):
        return (1, tuple(-p for p in _key(version)), "")
    return (2, (), version)


def _read_versions(work: Path) -> list[dict[str, Any]]:
    path = work / "versions.json"
    if not path.exists():
        return []
    versions: list[dict[str, Any]] = json.loads(path.read_text())
    for v in versions:
        v.setdefault("title", v["version"])
        v["aliases"] = list(v.get("aliases") or [])
    return versions


def _replace_dir(source: Path, target: Path) -> None:
    shutil.rmtree(target, ignore_errors=True)
    shutil.copytree(source, target)
    (target / "CNAME").unlink(missing_ok=True)  # only the root's counts


def _retire_legacy(work: Path, versions: set[str]) -> list[str]:
    """Turn a pre-versioning site at the root into redirects to latest/."""
    notes = []
    for entry in sorted(work.iterdir()):
        if entry.name in KEPT or entry.name in versions:
            continue
        if entry.is_dir() and not entry.is_symlink():
            redirected = 0
            for path in sorted(entry.rglob("*")):
                if not path.is_file():
                    continue
                if path.name == "index.html":
                    if REDIRECT_MARK in path.read_text(errors="replace"):
                        continue
                    relative = path.parent.relative_to(work).as_posix()
                    depth = len(path.parent.relative_to(work).parts)
                    path.write_text(_redirect("../" * depth + f"{LATEST}/{relative}/"))
                    redirected += 1
                else:
                    path.unlink()
            _prune_empty(entry)
            if redirected:
                notes.append(
                    f"{entry.name}/: {redirected} old pages redirect to latest/"
                )
        else:
            entry.unlink()
            notes.append(f"removed old {entry.name}")
    return notes


def _prune_empty(directory: Path) -> None:
    for path in sorted(directory.rglob("*"), reverse=True):
        if path.is_dir() and not any(path.iterdir()):
            path.rmdir()
    if directory.is_dir() and not any(directory.iterdir()):
        directory.rmdir()


def _redirect(target: str) -> str:
    url = html.escape(target, quote=True)
    return (
        '<!doctype html>\n<html><head><meta charset="utf-8">\n'
        f"{REDIRECT_MARK}\n<title>Redirecting</title>\n"
        f'<link rel="canonical" href="{url}">\n'
        f'<meta http-equiv="refresh" content="0; url={url}">\n'
        f"<script>location.replace({json.dumps(target)} + location.hash)</script>\n"
        f'</head><body><a href="{url}">{url}</a></body></html>\n'
    )


# ---------------------------------------------------------------------- git


def _git(*args: str, cwd: Path | None = None, stdin: str | None = None) -> str:
    done = subprocess.run(
        ["git", *args], cwd=cwd, input=stdin, text=True, check=True, capture_output=True
    )
    return done.stdout.strip()


def _remote_tip(remote: str, branch: str, repo: Path) -> str | None:
    found = subprocess.run(
        ["git", "ls-remote", "--exit-code", "--heads", remote, branch],
        capture_output=True,
        cwd=repo,
    )
    if found.returncode == 2:  # no such branch
        return None
    found.check_returncode()
    _git("fetch", "--quiet", remote, f"refs/heads/{branch}", cwd=repo)
    return _git("rev-parse", "FETCH_HEAD", cwd=repo)


def publish(
    site: Path,
    version: str,
    *,
    latest: str = "if-newest",
    title: str = "",
    remote: str = "origin",
    branch: str = "gh-pages",
    message: str = "",
    repo: Path | None = None,
) -> None:
    """Commit ``site`` as ``version`` onto the remote's branch and push it.

    ``repo`` is the git repository to work from (default: the current directory).
    """
    repo = (repo or Path.cwd()).resolve()
    if not (site / "index.html").exists():
        raise SystemExit(f"{site}: no index.html; build the site first.")
    site = site.resolve()
    llms = site / "llms.txt"
    if llms.exists():
        urls = re.findall(r"https?://[^\s<>()]+", llms.read_text())
        if urls and not all(f"/{version}/" in url for url in urls):
            raise SystemExit(
                f"{site} was not built for {version}: its llms.txt links to {urls[0]}. "
                f"Build it with `afh-docs build --version {version}`."
            )
    _ensure_identity(repo)
    for attempt in range(1, ATTEMPTS + 1):
        tip = _remote_tip(remote, branch, repo)
        if tip is None:  # the branch's first commit: an empty one to start from
            empty = _git("mktree", stdin="", cwd=repo)
            base = _git("commit-tree", empty, "-m", f"Start {branch}", cwd=repo)
        else:
            base = tip
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp) / branch
            _git("worktree", "add", "--quiet", "--detach", str(work), base, cwd=repo)
            try:
                notes = place(work, site, version, latest=latest, title=title)
                _git("add", "--all", cwd=work)
                if not _git("status", "--porcelain", cwd=work):
                    print(f"{branch} already holds this site as {version}.")
                    return
                text = message or f"Deploy {version}"
                text += "\n\n" + "\n".join(f"- {n}" for n in notes)
                _git("commit", "--quiet", "--message", text, cwd=work)
                pushed = subprocess.run(
                    ["git", "push", "--quiet", remote, f"HEAD:refs/heads/{branch}"],
                    cwd=work,
                )
                if pushed.returncode == 0:
                    print(f"Published {version} to {branch}: " + "; ".join(notes))
                    return
            finally:
                _git("worktree", "remove", "--force", str(work), cwd=repo)
        print(f"Push rejected (attempt {attempt} of {ATTEMPTS}); retrying.")
        time.sleep(5 * attempt)
    sys.exit(f"Could not push {branch} after {ATTEMPTS} attempts.")


def _ensure_identity(repo: Path) -> None:
    """In CI, commit as github-actions[bot] when git has no identity."""
    if os.environ.get("GITHUB_ACTIONS") != "true":
        return
    for key, value in (
        ("user.name", "github-actions[bot]"),
        ("user.email", "41898282+github-actions[bot]@users.noreply.github.com"),
    ):
        found = subprocess.run(
            ["git", "config", key], capture_output=True, text=True, cwd=repo
        )
        if not found.stdout.strip():
            _git("config", key, value, cwd=repo)
