"""The ``afh-docs`` command: build, serve, check and deploy an AFH docs site.

Run it from the site's root (the directory with mkdocs.yml)::

    afh-docs serve                 # preview, live
    afh-docs build                 # the site, strictly, into site/; then the checks
    afh-docs deploy --version 0.2  # publish site/ as 0.2 on gh-pages (latest if newest)
    afh-docs ci                    # what the shared workflow runs: build, and deploy
                                   # what the GitHub event calls for
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from importlib import resources
from pathlib import Path

from . import check, deploy, notebooks, schemas
from .config import SHARED_DIR, SITE_URL_ENV, Site

NEXT_TITLE = "next (unreleased)"


def prepare(site: Site) -> None:
    """Write the shared pieces and the generated pages; refuse a site that lacks the
    required settings."""
    problems = check.config_problems(site)
    if problems:
        raise SystemExit(_listed("mkdocs.yml", problems))
    shared = site.root / SHARED_DIR
    shutil.rmtree(shared, ignore_errors=True)
    package = resources.files("afh_docs")
    (shared / "overrides").mkdir(parents=True)
    (shared / ".gitignore").write_text("*\n")
    base = package.joinpath("base.yml").read_text()
    (shared / "base.yml").write_text(
        base.replace("primary: blue", f"primary: {site.color()}")
    )
    for item in package.joinpath("overrides").iterdir():
        if item.is_file():
            (shared / "overrides" / item.name).write_text(item.read_text())
    notebooks.convert_all(site.docs_dir)
    schemas.write_all(site.docs_dir, site.schemas())


def build(site: Site, version: str = "", *, strict: bool = True) -> Path:
    """Build the site (at its URL for ``version``) and check the result."""
    prepare(site)
    env = dict(os.environ)
    if version:
        root = site.default_site_url
        if root is None:
            raise SystemExit("site_url has no default URL to put versions under.")
        env[SITE_URL_ENV] = f"{root}{version}/"
    command = [_zensical(), "build", "--clean", "-f", str(site.path)]
    if strict:
        command.append("--strict")
    subprocess.run(command, cwd=site.root, env=env, check=True)
    problems = check.site_problems(site)
    if problems:
        raise SystemExit(_listed("the built site", problems))
    return site.site_dir


def _zensical() -> str:
    beside = Path(sys.executable).parent / "zensical"
    found = str(beside) if beside.exists() else shutil.which("zensical")
    if found is None:
        raise SystemExit("zensical is not installed: install afh-docs's dependencies.")
    return found


def _listed(what: str, problems: list[str]) -> str:
    return f"Problems in {what}:\n" + "\n".join(f"  - {p}" for p in problems)


def ci(site: Site, version: str = "", dev_branch: str = "next") -> None:
    """Build, and deploy what the GitHub event calls for.

    - a final release tag X.Y.Z: the X.Y series, latest if it is the newest;
    - a push to (or a manual run on) ``dev_branch``: next;
    - a manual run with a version: that version, latest if it is the newest;
    - anything else (pull requests, pre-release tags): a build only.
    """
    event = os.environ.get("GITHUB_EVENT_NAME", "")
    ref = os.environ.get("GITHUB_REF", "")
    target = version
    if not target and event == "push" and ref.startswith("refs/tags/"):
        target = deploy.series(ref.removeprefix("refs/tags/")) or ""
    elif (
        not target
        and event in ("push", "workflow_dispatch")
        and ref == f"refs/heads/{dev_branch}"
    ):
        target = deploy.NEXT
    print(
        f"afh-docs ci: event {event or '-'}, ref {ref or '-'}: "
        + (f"build and deploy {target}" if target else "build only")
    )
    built = build(site, target)
    if target:
        deploy.publish(
            built,
            target,
            latest="never" if target == deploy.NEXT else "if-newest",
            title=NEXT_TITLE if target == deploy.NEXT else "",
            message=f"Deploy {target} from {os.environ.get('GITHUB_SHA', '')[:12]}",
            repo=site.root,
        )


def main(argv: list[str] | None = None) -> int:
    """Run a command."""
    parser = argparse.ArgumentParser(
        prog="afh-docs",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("-f", "--config-file", default="mkdocs.yml")
    commands = parser.add_subparsers(dest="command", required=True)

    b = commands.add_parser("build", help="build the site into site/, then check it")
    b.add_argument("--version", default="", help="build at <site_url><version>/")
    b.add_argument(
        "--strict",
        action="store_true",
        default=True,
        help="the default: fail on warnings",
    )
    b.add_argument("--no-strict", dest="strict", action="store_false")

    s = commands.add_parser("serve", help="preview the site (zensical serve)")
    s.add_argument("args", nargs=argparse.REMAINDER, help="passed to zensical serve")

    commands.add_parser("check", help="check mkdocs.yml, and the built site if any")

    d = commands.add_parser("deploy", help="publish a built site to gh-pages")
    d.add_argument("--version", required=True, help="0.2, next, ...")
    d.add_argument(
        "--latest",
        choices=["if-newest", "always", "never"],
        default="if-newest",
        help="move latest/ to this version (default: if it is the newest release)",
    )
    d.add_argument("--title", default="", help="its name in the version selector")
    d.add_argument("--site", type=Path, help="the built site (default: site_dir)")
    d.add_argument("--remote", default="origin")
    d.add_argument("--branch", default="gh-pages")
    d.add_argument("--message", default="")

    c = commands.add_parser(
        "ci", help="build, and deploy what the GitHub event calls for"
    )
    c.add_argument("--version", default="", help="deploy this version (a manual run)")
    c.add_argument("--dev-branch", default="next", help="the branch deployed as next")

    args = parser.parse_args(argv)
    site = Site.load(args.config_file)
    if args.command == "build":
        build(site, args.version, strict=args.strict)
    elif args.command == "serve":
        prepare(site)
        command = [_zensical(), "serve", "-f", str(site.path), *args.args]
        return subprocess.run(command, cwd=site.root).returncode
    elif args.command == "check":
        problems = check.config_problems(site)
        if site.site_dir.is_dir():
            problems += check.site_problems(site)
        if problems:
            print(_listed(str(site.path), problems), file=sys.stderr)
            return 1
        print("No problems.")
    elif args.command == "deploy":
        title = args.title or (NEXT_TITLE if args.version == deploy.NEXT else "")
        deploy.publish(
            args.site or site.site_dir,
            args.version,
            latest=args.latest,
            title=title,
            remote=args.remote,
            branch=args.branch,
            message=args.message,
            repo=site.root,
        )
    elif args.command == "ci":
        ci(site, args.version, args.dev_branch)
    return 0


if __name__ == "__main__":
    sys.exit(main())
