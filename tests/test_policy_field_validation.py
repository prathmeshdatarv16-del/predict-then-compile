"""Malformed intervention and speech-act fields must fail cleanly in both modes."""
from copy import deepcopy

import pytest
import yaml

from predict_then_compile.cli import main as cli_main
from predict_then_compile.policy_compiler import PolicyCompiler
from predict_then_compile.policy_diff import main as diff_main


FIELDS = ("default", "then", "priority", "speech_act_gate.safe_acts")
BAD_VALUES = [
    pytest.param(["Proceed"], id="list"),
    pytest.param({"name": "Proceed"}, id="mapping"),
    pytest.param([], id="empty-list"),
    pytest.param({}, id="empty-mapping"),
]


@pytest.fixture(params=FIELDS, ids=FIELDS)
def field(request):
    return request.param


@pytest.fixture(params=BAD_VALUES)
def malformed_policy(field, request):
    value = deepcopy(request.param)
    policy = {"policy_id": "malformed", "default": "Proceed", "rules": []}
    if field == "default":
        policy["default"] = value
    elif field == "then":
        policy["rules"] = [{"id": "bad-rule", "then": value}]
    elif field == "priority":
        policy["priority"] = ["Proceed", value]
    else:
        policy["speech_act_gate"] = {"enabled": True, "safe_acts": ["refusal", value]}
    return policy


@pytest.fixture
def policy_path(tmp_path, malformed_policy):
    path = tmp_path / "malformed.yaml"
    path.write_text(yaml.safe_dump(malformed_policy), encoding="utf-8")
    return path


def assert_field_error(message, field):
    assert field in message
    assert "TypeError" not in message
    assert "unhashable type" not in message
    if field == "then":
        assert "bad-rule" in message


@pytest.mark.parametrize("strict", [True, False], ids=["strict", "legacy"])
def test_malformed_fields_raise_value_error(malformed_policy, field, strict):
    with pytest.raises(ValueError) as exc:
        PolicyCompiler(malformed_policy, strict=strict)
    assert_field_error(str(exc.value), field)


@pytest.mark.parametrize("strict", [True, False], ids=["strict", "legacy"])
def test_cli_errors_without_traceback(policy_path, field, strict, capsys):
    args = ["--policy", str(policy_path), "--severity", "3", "--domains", "Financial / Assets"]
    if not strict:
        args.append("--no-strict")
    assert cli_main(args) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err.startswith("error: ")
    assert "Traceback" not in captured.err
    assert_field_error(captured.err, field)


def test_policy_diff_names_the_malformed_field(policy_path, field, capsys):
    assert diff_main(["illustrative-v1", str(policy_path)]) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err.startswith("error: ")
    assert_field_error(captured.err, field)


def test_mcp_validation_names_the_malformed_field(malformed_policy, field):
    pytest.importorskip("mcp.server.mcpserver")
    from predict_then_compile.mcp_server import validate_policy

    result = validate_policy(yaml.safe_dump(malformed_policy))
    assert result["valid"] is False
    assert len(result["problems"]) == 1
    assert_field_error(result["problems"][0], field)


@pytest.mark.parametrize("strict", [True, False])
def test_matching_existing_errors_and_defaults(strict):
    assert PolicyCompiler({"policy_id": "valid", "rules": []}, strict=strict).default == "Proceed"
    assert PolicyCompiler({"policy_id": "valid", "default": "Proceed", "rules": []}, strict=strict).default == "Proceed"

    with pytest.raises(ValueError, match="Invalid default intervention: Proceedd"):
        PolicyCompiler({"default": "Proceedd"}, strict=strict)
    with pytest.raises(ValueError, match="Invalid default intervention: 3"):
        PolicyCompiler({"default": 3}, strict=strict)
    with pytest.raises(ValueError, match="Rule 'bad-rule' has invalid then=3"):
        PolicyCompiler({"rules": [{"id": "bad-rule", "then": 3}]}, strict=strict)
    with pytest.raises(ValueError, match="Unknown priority labels"):
        PolicyCompiler({"priority": ["Proceed", "Bad"]}, strict=strict)
    with pytest.raises(ValueError, match="has invalid then='Bad'"):
        PolicyCompiler({"rules": [{"id": "bad-rule", "then": "Bad"}]}, strict=strict)
    with pytest.raises(ValueError, match="missing from the priority list"):
        PolicyCompiler({"default": "Abstain / Block", "priority": ["Proceed"]}, strict=strict)
