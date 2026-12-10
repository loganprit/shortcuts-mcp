"""Running needs an allowlist, and the read tools never return secrets."""

from __future__ import annotations

import json
import plistlib
import sqlite3
from pathlib import Path

import pytest

from shortcuts_mcp import server
from shortcuts_mcp.config import get_run_allowlist
from shortcuts_mcp.parser import REDACTED, action_search_blob, parse_actions
from shortcuts_mcp.types import JsonValue

SECRETS = {
    "shell": "curl -H 'Authorization: Bearer sk-shell-secret' https://example.com",
    "applescript": 'do shell script "echo applescript-secret"',
    "javascript": "fetch('https://example.com?k=js-secret')",
    "ssh_password": "ssh-password-secret",
    "ssh_script": "cat ~/.ssh/id_ed25519 # ssh-script-secret",
    "header": "Bearer header-secret",
    "json_body": "json-body-secret",
    "dictionary_token": "dictionary-token-secret",
    "intent_api_key": "intent-api-key-secret",
}


def _text(value: str) -> dict[str, object]:
    """A Shortcuts token string, the shape most text parameters are stored in."""
    return {"Value": {"string": value}, "WFSerializationType": "WFTextTokenString"}


def _dictionary(key: str, value: str) -> dict[str, object]:
    return {
        "Value": {
            "WFDictionaryFieldValueItems": [
                {"WFItemType": 0, "WFKey": _text(key), "WFValue": _text(value)}
            ]
        },
        "WFSerializationType": "WFDictionaryFieldValue",
    }


def _action(identifier: str, **parameters: object) -> dict[str, object]:
    return {
        "WFWorkflowActionIdentifier": identifier,
        "WFWorkflowActionParameters": parameters,
    }


def _sensitive_plist() -> bytes:
    return plistlib.dumps(
        [
            _action(
                "is.workflow.actions.runshellscript",
                Script=SECRETS["shell"],
                Shell="/bin/zsh",
            ),
            _action(
                "is.workflow.actions.runapplescript", Script=SECRETS["applescript"]
            ),
            _action(
                "is.workflow.actions.runjavascriptonwebpage",
                WFJavaScript=SECRETS["javascript"],
            ),
            _action(
                "is.workflow.actions.runsshscript",
                WFSSHHost="nas.local",
                WFSSHUser="admin",
                WFSSHPassword=SECRETS["ssh_password"],
                WFSSHScript=_text(SECRETS["ssh_script"]),
            ),
            _action(
                "is.workflow.actions.downloadurl",
                WFURL="https://api.example.com/v1/items",
                WFHTTPMethod="POST",
                WFHTTPHeaders=_dictionary("Authorization", SECRETS["header"]),
                WFJSONValues=_dictionary("note", SECRETS["json_body"]),
            ),
            _action(
                "is.workflow.actions.dictionary",
                WFItems=_dictionary("access_token", SECRETS["dictionary_token"]),
            ),
            _action("com.example.app.SyncIntent", apiKey=SECRETS["intent_api_key"]),
            _action("is.workflow.actions.delay", WFDelayTime=5),
        ]
    )


def _assert_no_secrets(output: object) -> None:
    dumped = json.dumps(output, default=str)
    leaked = [name for name, secret in SECRETS.items() if secret in dumped]
    assert not leaked, f"secrets leaked: {leaked}"


@pytest.fixture
def sensitive_db(shortcuts_db: Path) -> Path:
    conn = sqlite3.connect(shortcuts_db)
    conn.execute(
        "UPDATE ZSHORTCUTACTIONS SET ZDATA = ? WHERE ZSHORTCUT = 1",
        (_sensitive_plist(),),
    )
    conn.commit()
    conn.close()
    return shortcuts_db


# Redaction


def test_parse_actions_redacts_scripts_passwords_headers_and_bodies() -> None:
    actions = parse_actions(_sensitive_plist())
    _assert_no_secrets([action.model_dump() for action in actions])
    _assert_no_secrets(action_search_blob(actions))

    by_id = {action.identifier: action.parameters for action in actions}
    assert by_id["is.workflow.actions.runshellscript"] == {
        "Script": REDACTED,
        "Shell": "/bin/zsh",
    }
    ssh = by_id["is.workflow.actions.runsshscript"]
    assert ssh["WFSSHPassword"] == REDACTED
    assert ssh["WFSSHScript"] == REDACTED
    assert ssh["WFSSHHost"] == "nas.local"
    download = by_id["is.workflow.actions.downloadurl"]
    assert download["WFHTTPHeaders"] == REDACTED
    assert download["WFURL"] == "https://api.example.com/v1/items"
    assert by_id["com.example.app.SyncIntent"] == {"apiKey": REDACTED}
    assert by_id["is.workflow.actions.delay"] == {"WFDelayTime": 5}


def test_dictionary_items_keep_their_names_but_not_sensitive_values() -> None:
    actions = parse_actions(_sensitive_plist())
    by_id = {action.identifier: action.parameters for action in actions}
    items = by_id["is.workflow.actions.dictionary"]["WFItems"]
    assert isinstance(items, dict)
    field = items["Value"]["WFDictionaryFieldValueItems"][0]  # type: ignore[index]
    assert field["WFKey"] == _text("access_token")
    assert field["WFValue"] == REDACTED


def test_dictionary_items_with_harmless_names_are_kept() -> None:
    blob = plistlib.dumps(
        [_action("is.workflow.actions.dictionary", WFItems=_dictionary("city", "Oslo"))]
    )
    assert parse_actions(blob)[0].parameters["WFItems"] == _dictionary("city", "Oslo")


async def test_get_shortcut_returns_redacted_actions(sensitive_db: Path) -> None:
    detail = await server.get_shortcut("Morning Routine")
    assert detail["actions"]
    _assert_no_secrets(detail)


async def test_action_search_cannot_probe_secret_contents(sensitive_db: Path) -> None:
    for secret in SECRETS.values():
        result = await server.search_shortcuts(secret, search_in="actions")
        assert result == {"shortcuts": []}
    found = await server.search_shortcuts("runshellscript", search_in="actions")
    assert [item["name"] for item in found["shortcuts"]] == ["Morning Routine"]


async def test_library_examples_are_redacted(sensitive_db: Path) -> None:
    result = await server.get_available_actions(
        source="library", include_examples=True, force_refresh=True
    )
    assert result["actions"]
    _assert_no_secrets(result)


# Allowlist


def test_allowlist_is_empty_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SHORTCUTS_ALLOW", raising=False)
    assert get_run_allowlist() == ()
    assert not server.is_runnable("Morning Routine")
    assert not server.is_runnable("")


def test_allowlist_parses_comma_separated_globs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SHORTCUTS_ALLOW", " Morning Routine , Lights *,, ")
    assert get_run_allowlist() == ("Morning Routine", "Lights *")
    assert server.is_runnable("Morning Routine")
    assert server.is_runnable("Lights Off")
    assert not server.is_runnable("morning routine")
    assert not server.is_runnable("Morning Routine 2")
    assert not server.is_runnable("Run Shell")


class _ExecutorSpy:
    def __init__(self) -> None:
        self.calls: list[str] = []

    async def applescript(
        self, name: str, input_value: JsonValue | None = None
    ) -> tuple[str, int, int]:
        self.calls.append(name)
        return "done", 1, 0

    async def url_scheme(
        self,
        name: str,
        input_value: JsonValue | None = None,
        timeout: int | None = None,
    ) -> None:
        self.calls.append(name)


@pytest.fixture
def executor(monkeypatch: pytest.MonkeyPatch) -> _ExecutorSpy:
    spy = _ExecutorSpy()
    monkeypatch.setattr(server, "run_via_applescript", spy.applescript)
    monkeypatch.setattr(server, "run_via_url_scheme", spy.url_scheme)
    return spy


@pytest.mark.parametrize("wait_for_result", [True, False])
async def test_run_refuses_shortcuts_outside_the_allowlist(
    monkeypatch: pytest.MonkeyPatch, executor: _ExecutorSpy, wait_for_result: bool
) -> None:
    monkeypatch.setenv("SHORTCUTS_ALLOW", "Lights *")
    with pytest.raises(PermissionError, match="Shortcut not allowed"):
        await server.run_shortcut("Run Shell", "rm -rf ~", wait_for_result)
    assert executor.calls == []


@pytest.mark.parametrize("wait_for_result", [True, False])
async def test_run_executes_allowed_shortcuts(
    monkeypatch: pytest.MonkeyPatch, executor: _ExecutorSpy, wait_for_result: bool
) -> None:
    monkeypatch.setenv("SHORTCUTS_ALLOW", "Lights *")
    result = await server.run_shortcut("Lights Off", None, wait_for_result)
    assert result["success"] is True
    assert executor.calls == ["Lights Off"]


async def test_refusal_reaches_mcp_clients_as_a_tool_error(
    monkeypatch: pytest.MonkeyPatch, executor: _ExecutorSpy
) -> None:
    monkeypatch.delenv("SHORTCUTS_ALLOW", raising=False)
    with pytest.raises(Exception, match="Shortcut not allowed"):
        await server.mcp.call_tool("run_shortcut", {"name": "Morning Routine"})
    assert executor.calls == []


# Annotations


async def test_tool_annotations() -> None:
    tools = {tool.name: tool for tool in await server.mcp.list_tools()}
    run = tools.pop("run_shortcut").annotations
    assert run is not None
    assert run.readOnlyHint is False
    assert run.destructiveHint is True
    assert run.openWorldHint is True
    assert tools, "expected read tools besides run_shortcut"
    for name, tool in tools.items():
        assert tool.annotations is not None, name
        assert tool.annotations.readOnlyHint is True, name
