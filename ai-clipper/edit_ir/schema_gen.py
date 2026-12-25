"""Write the Edit IR JSON Schema (consumed by the panel's TS types). `python -m edit_ir.schema_gen`."""

from __future__ import annotations

import json
from pathlib import Path

from .model import SCHEMA_VERSION, EditIR

SCHEMA_PATH = Path(__file__).parent / "schema" / f"edit_ir.v{SCHEMA_VERSION.split('.')[0]}.schema.json"


def render() -> str:
    return json.dumps(EditIR.model_json_schema(mode="serialization"), indent=2, sort_keys=True) + "\n"


if __name__ == "__main__":
    SCHEMA_PATH.write_text(render())
    print(SCHEMA_PATH)
