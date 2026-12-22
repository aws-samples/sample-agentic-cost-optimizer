#!/usr/bin/env python3
"""Generate infra/constants/event-statuses.ts from src/shared/event_statuses.py.

Usage: generate-event-statuses.py <output-path>

src/shared/event_statuses.py is the single source of truth for event status
strings. This script mirrors it into a TypeScript module so the Step
Functions workflow (infra/lib/workflow.ts) can't drift from the Python
values that actually get written to DynamoDB.
"""

import importlib.util
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
EVENT_STATUSES_PATH = REPO_ROOT / "src" / "shared" / "event_statuses.py"

# Load the module by file path rather than `from src.shared.event_statuses import ...`.
# Importing through the package runs src/shared/__init__.py, which imports boto3, so
# prebuild would fail on any python3 that lacks boto3.
_spec = importlib.util.spec_from_file_location("event_statuses", EVENT_STATUSES_PATH)
_module = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_module)
EventStatus = _module.EventStatus

HEADER = """// GENERATED FILE — do not edit by hand.
// Source of truth: src/shared/event_statuses.py
// Regenerated automatically by `npm run generate-event-statuses` (part of `npm run build`).
"""


def render(statuses: dict[str, str]) -> str:
    entries = "\n".join(f"  {name}: '{value}'," for name, value in statuses.items())
    return (
        f"{HEADER}\n"
        f"export const EventStatus = {{\n{entries}\n}} as const;\n\n"
        f"export type EventStatusType = (typeof EventStatus)[keyof typeof EventStatus];\n"
    )


def main() -> None:
    if len(sys.argv) != 2:
        sys.exit("Usage: generate-event-statuses.py <output-path>")
    output_path = Path(sys.argv[1])
    statuses = {name: value for name, value in vars(EventStatus).items() if name.isupper() and isinstance(value, str)}
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(render(statuses))


if __name__ == "__main__":
    main()
