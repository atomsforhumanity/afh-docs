"""JSON Schemas of a package's models, written into the docs at build time.

A site lists them in its mkdocs.yml::

    extra:
      afh:
        schemas:
          ProgramInput: qcdata:ProgramInput      # a pydantic model
          Settings: linus:settings_schema        # or a callable returning a dict

and a build writes ``docs/schemas/<Name>.json``, served beside each version's pages at
``/<version>/schemas/<Name>.json``. The directory is generated: keep it in .gitignore.
"""

from __future__ import annotations

import importlib
import json
import shutil
from pathlib import Path
from typing import Any

DIRECTORY = "schemas"


def write_all(docs_dir: Path, schemas: dict[str, str]) -> list[Path]:
    """Replace ``docs_dir/schemas`` with one file per entry; return the files."""
    target = docs_dir / DIRECTORY
    if not schemas:
        return []
    shutil.rmtree(target, ignore_errors=True)
    target.mkdir(parents=True)
    written = []
    for name, spec in sorted(schemas.items()):
        path = target / f"{name}.json"
        path.write_text(json.dumps(schema(spec), indent=2, sort_keys=True) + "\n")
        written.append(path)
    return written


def schema(spec: str) -> dict[str, Any]:
    """The JSON Schema ``module:attr`` names: a pydantic model, a callable or a dict."""
    module_name, sep, attr = spec.partition(":")
    if not sep or not module_name or not attr:
        raise SystemExit(f"Schema {spec!r}: expected 'module:attr'.")
    obj: Any = importlib.import_module(module_name)
    for part in attr.split("."):
        obj = getattr(obj, part)
    if hasattr(obj, "model_json_schema"):
        value = obj.model_json_schema()
    elif callable(obj):
        value = obj()
    else:
        value = obj
    if isinstance(value, str):
        value = json.loads(value)
    if not isinstance(value, dict):
        raise SystemExit(f"Schema {spec!r}: got {type(value).__name__}, not a dict.")
    return value
