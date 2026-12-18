"""Regression tests for InfraRescue's simulated diagnostic command parser."""
import ast
from pathlib import Path
from types import SimpleNamespace

import pytest


APP_PATH = Path(__file__).with_name("app.py")
TREE = ast.parse(APP_PATH.read_text(encoding="utf-8"))

# Load only the pure scenario/command definitions so tests do not launch Streamlit.
wanted_assignments = {"SCENARIOS", "HELP_TEXT", "SUPPORTED_COMMANDS"}
selected = []
for node in TREE.body:
    if isinstance(node, ast.Assign):
        names = {target.id for target in node.targets if isinstance(target, ast.Name)}
        if names & wanted_assignments:
            selected.append(node)
    elif isinstance(node, ast.FunctionDef) and node.name in {"normalize_command", "run_command"}:
        selected.append(node)

namespace = {"st": SimpleNamespace(session_state=SimpleNamespace(resolved=False))}
exec(compile(ast.fix_missing_locations(ast.Module(body=selected, type_ignores=[])), str(APP_PATH), "exec"), namespace)
normalize_command = namespace["normalize_command"]
run_command = namespace["run_command"]
SCENARIOS = namespace["SCENARIOS"]


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("logs api", "logs api"),
        ("  LOGS   API  ", "logs api"),
        ("logos api", "logs api"),
        ("log api", "logs api"),
        ("api logs", "logs api"),
        ("logs-api", "logs api"),
        ("logs_api", "logs api"),
        ("logsapi", "logs api"),
        ("check database", "check db"),
        ("show status", "status"),
        ("commands", "help"),
    ],
)
def test_normalize_command(raw, expected):
    assert normalize_command(raw) == expected


@pytest.mark.parametrize("scenario_key", list(SCENARIOS))
def test_logs_api_returns_scenario_logs(scenario_key):
    case = SCENARIOS[scenario_key]
    namespace["st"].session_state.resolved = False
    assert run_command("logs api", case) == case["logs"]
    assert run_command("logos api", case) == case["logs"]


@pytest.mark.parametrize("scenario_key", list(SCENARIOS))
def test_diagnostic_commands_return_scenario_evidence(scenario_key):
    case = SCENARIOS[scenario_key]
    namespace["st"].session_state.resolved = False
    assert run_command("check db", case) == case["db"]
    assert run_command("check dns", case) == case["dns"]
    assert run_command("check disk", case) == case["disk"]
    assert run_command("check cpu", case) == case["cpu"]
    assert "INCIDENT ACTIVE" in run_command("status", case)
    assert "->" in run_command("topology", case)


def test_unknown_command_has_helpful_error():
    result = run_command("made-up-command", SCENARIOS["01 · API outage"])
    assert "Command not recognized: made-up-command" in result
    assert "Type help" in result


def test_help_lists_supported_commands():
    result = run_command("help", SCENARIOS["01 · API outage"])
    for command in ("logs api", "check db", "check dns", "check disk", "check cpu", "topology"):
        assert command in result


def test_logs_api_reports_recovery_after_resolution():
    namespace["st"].session_state.resolved = True
    case = SCENARIOS["01 · API outage"]
    assert run_command("logs api", case) == case["recovery"]
    namespace["st"].session_state.resolved = False
