"""Notebooks as pages: each docs/**/*.ipynb becomes a Markdown page beside it.

Zensical has no notebook plugin (and skips mknotebooks without a word), so a build
writes ``name.md`` from ``name.ipynb`` first, with the outputs the notebook saved: HTML
as it is (scripts included), images inline, text in a code block. The nav names the
``.md``; the generated files carry a first-line marker, belong in .gitignore, and are
never written over a Markdown file without the marker.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

MARKER = "<!-- afh-docs: generated from {name}; edit the notebook, not this file. -->"
_ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


def convert_all(docs_dir: Path) -> list[Path]:
    """Write a page for every notebook under ``docs_dir``; return the pages written."""
    written = []
    for notebook in sorted(docs_dir.rglob("*.ipynb")):
        if ".ipynb_checkpoints" in notebook.parts:
            continue
        page = notebook.with_suffix(".md")
        if page.exists() and not _generated(page):
            raise SystemExit(
                f"{page} exists and was not generated from {notebook.name}: rename one."
            )
        text = convert(json.loads(notebook.read_text()), notebook.name)
        if not page.exists() or page.read_text() != text:
            page.write_text(text)
        written.append(page)
    return written


def _generated(page: Path) -> bool:
    with page.open() as f:
        return f.readline().startswith("<!-- afh-docs: generated from ")


def convert(notebook: dict[str, Any], name: str) -> str:
    """A notebook as Markdown: its cells in order, with their saved outputs."""
    language = (
        notebook.get("metadata", {}).get("language_info", {}).get("name") or "python"
    )
    blocks = [MARKER.format(name=name)]
    for cell in notebook.get("cells", []):
        source = _text(cell.get("source", "")).strip("\n")
        kind = cell.get("cell_type")
        if kind == "markdown" or kind == "raw":
            blocks.append(source)
        elif kind == "code":
            if source.strip():
                blocks.append(_fence(source, language))
            blocks.extend(_output(o) for o in cell.get("outputs", []))
    return "\n\n".join(b for b in blocks if b) + "\n"


def _output(output: dict[str, Any]) -> str:
    kind = output.get("output_type")
    if kind == "stream":
        return _fence(_ANSI.sub("", _text(output.get("text", ""))).rstrip("\n"), "text")
    if kind == "error":
        trace = "\n".join(output.get("traceback", []))
        return _fence(_ANSI.sub("", trace), "text")
    data = output.get("data", {})
    if "text/html" in data:
        html = _text(data["text/html"]).strip()
        return f'<div class="afh-notebook-output">\n{html}\n</div>'
    for mime in ("image/png", "image/jpeg"):
        if mime in data:
            encoded = _text(data[mime]).replace("\n", "")
            return f'<p><img alt="" src="data:{mime};base64,{encoded}"></p>'
    if "image/svg+xml" in data:
        return f"<div>\n{_text(data['image/svg+xml']).strip()}\n</div>"
    if "text/markdown" in data:
        return _text(data["text/markdown"])
    if "text/plain" in data:
        return _fence(_text(data["text/plain"]).rstrip("\n"), "text")
    return ""


def _text(value: str | list[str]) -> str:
    return value if isinstance(value, str) else "".join(value)


def _fence(text: str, language: str) -> str:
    ticks = "```"
    while ticks in text:
        ticks += "`"
    return f"{ticks}{language}\n{text}\n{ticks}"
