"""Response contract checks with JSON Schema (framework/schemas/loanpath.schema.json)."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker

SCHEMA_FILE = Path(__file__).parent / "schemas" / "loanpath.schema.json"
DEFINITIONS = json.loads(SCHEMA_FILE.read_text(encoding="utf-8"))["$defs"]

_formats = FormatChecker()


@_formats.checks("date-time", raises=ValueError)
def _is_utc_timestamp(value) -> bool:
    """Timestamps must be ISO 8601 *with* a timezone, so clients never have to guess."""
    if not isinstance(value, str):
        return True
    return datetime.fromisoformat(value.replace("Z", "+00:00")).tzinfo is not None


def assert_schema(instance, name: str) -> None:
    if name not in DEFINITIONS:
        raise KeyError(f"No contract named '{name}'. Known: {', '.join(sorted(DEFINITIONS))}")
    validator = Draft202012Validator({"$ref": f"#/$defs/{name}", "$defs": DEFINITIONS}, format_checker=_formats)
    errors = sorted(validator.iter_errors(instance), key=lambda error: list(error.absolute_path))
    if errors:
        lines = [f"  - {'/'.join(map(str, e.absolute_path)) or '(root)'}: {e.message}" for e in errors[:20]]
        raise AssertionError(f"Response breaks the '{name}' contract:\n" + "\n".join(lines))
