"""Unit tests for scripts/generate-event-statuses.py."""

import importlib.util
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT_PATH = REPO_ROOT / "scripts" / "generate-event-statuses.py"

_spec = importlib.util.spec_from_file_location("generate_event_statuses", SCRIPT_PATH)
generate_event_statuses = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(generate_event_statuses)


def test_render_mirrors_provided_statuses():
    output = generate_event_statuses.render({"FOO": "FOO", "BAR": "BAR_VALUE"})

    assert "FOO: 'FOO'," in output
    assert "BAR: 'BAR_VALUE'," in output
    assert "export const EventStatus" in output
    assert "as const" in output
    assert "export type EventStatusType" in output


def test_render_preserves_insertion_order():
    output = generate_event_statuses.render({"A": "1", "B": "2", "C": "3"})

    assert output.index("A: '1'") < output.index("B: '2'") < output.index("C: '3'")


def test_main_mirrors_every_real_event_status(tmp_path, monkeypatch):
    from src.shared.event_statuses import EventStatus

    output_path = tmp_path / "event-statuses.ts"
    monkeypatch.setattr("sys.argv", ["generate-event-statuses.py", str(output_path)])

    generate_event_statuses.main()

    content = output_path.read_text()
    expected = {name: value for name, value in vars(EventStatus).items() if not name.startswith("_")}

    assert expected, "EventStatus should not be empty"
    for name, value in expected.items():
        assert f"{name}: '{value}'," in content
    assert "GENERATED FILE" in content


def test_script_runs_without_third_party_packages(tmp_path):
    """prebuild calls bare `python3`, so the script must not pull in boto3 via src/shared/__init__.py."""
    import subprocess
    import sys

    output_path = tmp_path / "event-statuses.ts"
    check = (
        "import runpy, sys; "
        f"sys.argv = ['generate-event-statuses.py', {str(output_path)!r}]; "
        f"runpy.run_path({str(SCRIPT_PATH)!r}, run_name='__main__'); "
        "assert 'boto3' not in sys.modules, 'generator imported boto3'"
    )
    subprocess.run([sys.executable, "-I", "-c", check], check=True)

    assert "AGENT_BACKGROUND_TASK_COMPLETED" in output_path.read_text()


def test_main_skips_non_string_and_non_constant_attributes(tmp_path, monkeypatch):
    class FakeStatus:
        DONE = "DONE"
        TERMINAL = {"DONE"}
        helper_value = "x"

    output_path = tmp_path / "event-statuses.ts"
    monkeypatch.setattr(generate_event_statuses, "EventStatus", FakeStatus)
    monkeypatch.setattr("sys.argv", ["generate-event-statuses.py", str(output_path)])

    generate_event_statuses.main()

    content = output_path.read_text()
    assert "DONE: 'DONE'," in content
    assert "TERMINAL" not in content
    assert "helper_value" not in content
