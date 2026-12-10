"""Reading a site's mkdocs.yml without building it: its nav, site_url and plugins."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any

import yaml

#: Where `afh-docs` writes the shared pieces, relative to the site's root.
SHARED_DIR = ".afh-docs"
INHERIT = f"{SHARED_DIR}/base.yml"
#: The environment variable each site's site_url reads, so a version builds at its URL.
SITE_URL_ENV = "DOCS_SITE_URL"


@dataclass(frozen=True)
class Tagged:
    """A YAML value with a tag this reader doesn't evaluate (!ENV, !!python/...)."""

    tag: str
    value: Any


class _Loader(yaml.SafeLoader):
    pass


def _tagged(loader: _Loader, suffix: str, node: yaml.Node) -> Tagged:
    value: Any
    if isinstance(node, yaml.SequenceNode):
        value = loader.construct_sequence(node, deep=True)
    elif isinstance(node, yaml.MappingNode):
        value = loader.construct_mapping(node, deep=True)
    else:
        value = loader.construct_scalar(node)  # type: ignore[arg-type]
    return Tagged(node.tag, value)


_Loader.add_multi_constructor("!", _tagged)
_Loader.add_multi_constructor("tag:yaml.org,2002:python/", _tagged)


@dataclass
class Site:
    """A site's configuration, as written (the inherited base is not merged in)."""

    root: Path
    path: Path
    raw: dict[str, Any]

    @classmethod
    def load(cls, path: str | Path = "mkdocs.yml") -> Site:
        """Read ``path``; its directory is the site's root."""
        path = Path(path).resolve()
        if not path.exists():
            raise SystemExit(
                f"{path}: no such file. Run afh-docs from the site's root."
            )
        raw = yaml.load(path.read_text(), Loader=_Loader) or {}
        if not isinstance(raw, dict):
            raise SystemExit(f"{path}: not a mapping.")
        return cls(path.parent, path, raw)

    @property
    def docs_dir(self) -> Path:
        """The Markdown sources' directory."""
        return self.root / str(self.raw.get("docs_dir", "docs"))

    @property
    def site_dir(self) -> Path:
        """Where a build writes the site."""
        return self.root / str(self.raw.get("site_dir", "site"))

    @property
    def default_site_url(self) -> str | None:
        """The site's root URL: the default of ``!ENV [DOCS_SITE_URL, <url>]``."""
        value = self.raw.get("site_url")
        if isinstance(value, Tagged) and isinstance(value.value, list):
            url = value.value[-1]
        else:
            url = value
        if not isinstance(url, str) or not url:
            return None
        return url if url.endswith("/") else url + "/"

    def plugins(self) -> dict[str, dict[str, Any]]:
        """The site's plugins by name, with their options."""
        out: dict[str, dict[str, Any]] = {}
        for entry in self.raw.get("plugins") or []:
            if isinstance(entry, str):
                out[entry] = {}
            elif isinstance(entry, dict):
                for name, options in entry.items():
                    out[name] = dict(options or {})
        return out

    def markdown_extensions(self) -> set[str]:
        """The names of the site's Markdown extensions."""
        out: set[str] = set()
        for entry in self.raw.get("markdown_extensions") or []:
            out.update([entry] if isinstance(entry, str) else entry)
        return out

    def color(self) -> str:
        """``extra.afh.color``: the site's primary color (default blue)."""
        extra = self.raw.get("extra") or {}
        return str((extra.get("afh") or {}).get("color") or "blue")

    def schemas(self) -> dict[str, str]:
        """``extra.afh.schemas``: JSON Schema file name to ``module:attr``."""
        extra = self.raw.get("extra") or {}
        schemas = (extra.get("afh") or {}).get("schemas") or {}
        if not isinstance(schemas, dict):
            raise SystemExit("extra.afh.schemas must map names to 'module:attr'.")
        return {str(k): str(v) for k, v in schemas.items()}

    def nav_pages(self) -> list[str]:
        """The pages the nav names, relative to docs_dir; all Markdown without a nav."""
        nav = self.raw.get("nav")
        if nav is None:
            return sorted(
                p.relative_to(self.docs_dir).as_posix()
                for p in self.docs_dir.rglob("*.md")
                if SHARED_DIR not in p.parts
            )
        pages: list[str] = []
        _walk(nav, pages)
        return pages


def _walk(node: Any, pages: list[str]) -> None:
    if isinstance(node, str):
        if "://" not in node:
            pages.append(node)
    elif isinstance(node, list):
        for item in node:
            _walk(item, pages)
    elif isinstance(node, dict):
        for value in node.values():
            _walk(value, pages)


def page_html(page: str) -> str:
    """The HTML file a page becomes, with directory URLs: a/b.md -> a/b/index.html."""
    path = PurePosixPath(page)
    stem = path.with_suffix("")
    if stem.name in ("index", "README"):
        return (stem.parent / "index.html").as_posix()
    return (stem / "index.html").as_posix()
