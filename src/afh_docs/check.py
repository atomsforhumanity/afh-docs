"""What every AFH site must have, checked before and after a build.

Zensical skips plugins it doesn't support without a warning, even with --strict, so a
build that "succeeds" can still lack pages; `site_problems` catches that.
"""

from __future__ import annotations

import fnmatch
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit

from .config import INHERIT, SITE_URL_ENV, Site, Tagged, page_html

#: Markdown extensions every site lists (its list replaces the base's).
REQUIRED_EXTENSIONS = (
    "toc",
    "admonition",
    "pymdownx.details",
    "pymdownx.superfences",
    "pymdownx.highlight",
)
#: Plugins every site lists.
REQUIRED_PLUGINS = ("search", "llmstxt")
LLMS = ("llms.txt", "llms-full.txt")
#: The theme's primary colors.
COLORS = frozenset(
    (
        "red", "pink", "purple", "deep-purple", "indigo", "blue", "light-blue", "cyan",
        "teal", "green", "light-green", "lime", "yellow", "amber", "orange",
        "deep-orange", "brown", "grey", "blue-grey", "black", "white",
    )
)  # fmt: skip


def config_problems(site: Site) -> list[str]:
    """What the site's mkdocs.yml lacks."""
    raw = site.raw
    problems = []
    if raw.get("INHERIT") != INHERIT:
        problems.append(f"mkdocs.yml must start with `INHERIT: {INHERIT}`.")
    url = raw.get("site_url")
    if not (
        isinstance(url, Tagged)
        and url.tag == "!ENV"
        and isinstance(url.value, list)
        and url.value[0] == SITE_URL_ENV
        and len(url.value) == 2
    ):
        problems.append(
            f"site_url must be `!ENV [{SITE_URL_ENV}, "
            '"https://<name>.docs.afh.org/"]`, '
            "so each version builds at its own URL."
        )
    for key in ("site_name", "repo_url"):
        if not raw.get(key):
            problems.append(f"mkdocs.yml has no {key}.")
    extensions = site.markdown_extensions()
    for name in REQUIRED_EXTENSIONS:
        if name not in extensions:
            problems.append(f"markdown_extensions lacks {name}.")
    plugins = site.plugins()
    for name in REQUIRED_PLUGINS:
        if name not in plugins:
            problems.append(f"plugins lacks {name}.")
    llmstxt = plugins.get("llmstxt", {})
    if "llmstxt" in plugins:
        if llmstxt.get("full_output") != LLMS[1]:
            problems.append(f"llmstxt needs `full_output: {LLMS[1]}`.")
        globs = [g for pages in (llmstxt.get("sections") or {}).values() for g in pages]
        for page in site.nav_pages():
            if not any(fnmatch.fnmatch(page, g) for g in globs):
                problems.append(
                    f"{page} is in no llmstxt section: "
                    "agents would not get its Markdown."
                )
    for page in site.nav_pages():
        if page.endswith(".ipynb"):
            problems.append(
                f"nav names {page}: name the page afh-docs writes, "
                f"{page[: -len('.ipynb')]}.md."
            )
    if site.color().replace(" ", "-") not in COLORS:
        problems.append(
            f"extra.afh.color {site.color()!r} is not one of {sorted(COLORS)}."
        )
    if "theme" in raw and {"name", "variant", "palette"} & set(raw["theme"] or {}):
        problems.append(
            "theme name, variant and palette come from afh-docs; drop them "
            "(set the color with `extra: afh: color:`)."
        )
    return problems


def site_problems(site: Site, site_dir: Path | None = None) -> list[str]:
    """What the built site lacks: a page for every nav entry, and the llms files."""
    built = site_dir or site.site_dir
    problems = []
    if not built.is_dir():
        return [f"{built}: not built."]
    for page in site.nav_pages():
        if page.endswith(".md") and not (built / page_html(page)).exists():
            problems.append(f"{page} is in the nav, but the build made no page for it.")
    for name in LLMS:
        if not (built / name).exists():
            problems.append(f"the build made no {name}.")
    problems.extend(broken_links(built))
    return problems


class _Links(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.links: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        for name, value in attrs:
            if (
                value
                and name in ("href", "src")
                and tag in ("a", "img", "link", "script")
            ):
                self.links.append(value)


def broken_links(built: Path) -> list[str]:
    """Relative links in the built HTML that lead to no file in the site.

    Strict builds miss some (those in HTML that plugins such as markdown-exec emit).
    Links that leave the site (the version selector's ../), absolute paths, other
    schemes and fragments within a page are not checked; nor is 404.html, whose links
    are absolute.
    """
    root = built.resolve()
    problems = []
    for page in sorted(root.rglob("*.html")):
        if page.name == "404.html" and page.parent == root:
            continue
        parser = _Links()
        parser.feed(page.read_text(errors="replace"))
        for link in sorted(set(parser.links)):
            parts = urlsplit(link)
            if parts.scheme or parts.netloc or not parts.path or link.startswith("/"):
                continue
            target = (page.parent / unquote(parts.path)).resolve()
            if not target.is_relative_to(root):
                continue
            if target.is_dir():
                target = target / "index.html"
            if not target.exists():
                where = page.relative_to(root).as_posix()
                problems.append(f"{where} links to {link}, which is not in the site.")
    return problems
