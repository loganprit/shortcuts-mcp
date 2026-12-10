"""Running needs an allowlist, and the read tools never return secrets."""

from __future__ import annotations

import json
import plistlib
import re
import sqlite3
from pathlib import Path

import pytest
from mcp.server.fastmcp.exceptions import ToolError

from shortcuts_mcp import server
from shortcuts_mcp.config import get_run_allowlist
from shortcuts_mcp.parser import (
    REDACTED,
    action_search_blob,
    is_sensitive_name,
    parse_actions,
    redact_text,
)
from shortcuts_mcp.types import JsonValue

# Each secret carries a marker with no characters JSON would escape, so a
# substring check on serialized output can't miss it.
SECRETS = {
    "shell": "curl -H 'Authorization: Bearer SECRETshellbody' https://example.com",
    "applescript": 'do shell script "echo SECRETapplescript"',
    "javascript": "fetch('https://example.com?k=SECRETjavascript')",
    "ssh_password": "SECRETsshpassword",
    "ssh_key": "SECRETsshkey",
    "ssh_script": "cat ~/.ssh/id_ed25519 # SECRETsshscript",
    "header": "Bearer SECRETheader",
    "json_body": "SECRETjsonbody",
    "form_body": "SECRETformbody",
    "url_password": "SECRETurlpassword",
    "url_query": "SECRETurlquery",
    "dictionary_token": "SECRETdictionarytoken",
    "nested_api_key": "SECRETnestedapikey",
    "set_value": "SECRETsetvalue",
    "text_bearer": "SECRETtextbearer",
    "intent_api_key": "SECRETintentapikey",
}
MARKERS = {
    name: match.group(0)
    for name, secret in SECRETS.items()
    if (match := re.search(r"SECRET\w+", secret))
}
DESCRIPTOR = {"BundleIdentifier": "com.example.app", "Name": "SyncIntent"}


def _text(value: str) -> dict[str, object]:
    """A Shortcuts token string, the shape most text parameters are stored in."""
    return {"Value": {"string": value}, "WFSerializationType": "WFTextTokenString"}


def _items(*items: dict[str, object]) -> dict[str, object]:
    return {
        "Value": {"WFDictionaryFieldValueItems": list(items)},
        "WFSerializationType": "WFDictionaryFieldValue",
    }


def _item(key: str, value: object, item_type: int = 0) -> dict[str, object]:
    return {"WFItemType": item_type, "WFKey": _text(key), "WFValue": value}


def _dictionary(key: str, value: str) -> dict[str, object]:
    return _items(_item(key, _text(value)))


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
                WFSSHKey=SECRETS["ssh_key"],
                WFSSHScript=_text(SECRETS["ssh_script"]),
            ),
            _action(
                "is.workflow.actions.downloadurl",
                WFURL=(
                    f"https://admin:{SECRETS['url_password']}@api.example.com/v1"
                    f"?api_key={SECRETS['url_query']}&page=2"
                ),
                WFHTTPMethod="POST",
                ShowHeaders=True,
                WFHTTPHeaders=_dictionary("Authorization", SECRETS["header"]),
                WFJSONValues=_dictionary("note", SECRETS["json_body"]),
                WFFormValues=_dictionary("field", SECRETS["form_body"]),
            ),
            _action(
                "is.workflow.actions.dictionary",
                WFItems=_items(
                    _item("access_token", _text(SECRETS["dictionary_token"])),
                    _item("description", _text("Weekly sync")),
                    _item(
                        "service",
                        _dictionary("API Key", SECRETS["nested_api_key"]),
                        item_type=1,
                    ),
                ),
            ),
            _action(
                "is.workflow.actions.setvalueforkey",
                WFDictionaryKey="password",
                WFDictionaryValue=SECRETS["set_value"],
            ),
            _action(
                "is.workflow.actions.gettext",
                WFTextActionText=f"Authorization: Bearer {SECRETS['text_bearer']}",
            ),
            _action(
                "com.example.app.SyncIntent",
                AppIntentDescriptor=DESCRIPTOR,
                description="Weekly sync",
                apiKey=SECRETS["intent_api_key"],
            ),
            _action("is.workflow.actions.delay", WFDelayTime=5),
        ]
    )


def _assert_no_secrets(output: object) -> None:
    dumped = json.dumps(output, default=str)
    leaked = [name for name, marker in MARKERS.items() if marker in dumped]
    assert not leaked, f"secrets leaked: {leaked}"


def _by_id() -> dict[str, dict[str, object]]:
    return {
        action.identifier: action.parameters
        for action in parse_actions(_sensitive_plist())
    }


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


def test_parse_actions_leaks_no_secret() -> None:
    actions = parse_actions(_sensitive_plist())
    _assert_no_secrets([action.model_dump() for action in actions])
    _assert_no_secrets(action_search_blob(actions))


def test_scripts_passwords_and_ssh_keys_are_redacted() -> None:
    by_id = _by_id()
    assert by_id["is.workflow.actions.runshellscript"] == {
        "Script": REDACTED,
        "Shell": "/bin/zsh",
    }
    assert by_id["is.workflow.actions.runsshscript"] == {
        "WFSSHHost": "nas.local",
        "WFSSHUser": "admin",
        "WFSSHPassword": REDACTED,
        "WFSSHKey": REDACTED,
        "WFSSHScript": REDACTED,
    }


def test_requests_keep_their_shape_but_not_credentials() -> None:
    download = _by_id()["is.workflow.actions.downloadurl"]
    assert download == {
        "WFURL": f"https://{REDACTED}@api.example.com/v1?api_key={REDACTED}&page=2",
        "WFHTTPMethod": "POST",
        "ShowHeaders": True,
        "WFHTTPHeaders": REDACTED,
        "WFJSONValues": REDACTED,
        "WFFormValues": REDACTED,
    }


def test_dictionary_items_keep_their_names_but_not_sensitive_values() -> None:
    items = _by_id()["is.workflow.actions.dictionary"]["WFItems"]
    assert items == _items(
        _item("access_token", REDACTED),
        _item("description", _text("Weekly sync")),
        _item("service", _items(_item("API Key", REDACTED)), item_type=1),
    )


def test_set_dictionary_value_is_redacted_by_its_key() -> None:
    assert _by_id()["is.workflow.actions.setvalueforkey"] == {
        "WFDictionaryKey": "password",
        "WFDictionaryValue": REDACTED,
    }


def test_bearer_credentials_in_free_text_are_redacted() -> None:
    assert _by_id()["is.workflow.actions.gettext"] == {
        "WFTextActionText": f"Authorization: Bearer {REDACTED}",
    }


def test_app_intent_identity_and_descriptions_are_kept() -> None:
    assert _by_id()["com.example.app.SyncIntent"] == {
        "AppIntentDescriptor": DESCRIPTOR,
        "description": "Weekly sync",
        "apiKey": REDACTED,
    }


@pytest.mark.parametrize(
    "name",
    ["Script", "WFJavaScript", "WFSSHScript", "API Key", "X-Api-Key", "auth", "pwd"]
    + ["Bearer", "access_key", "sessionid", "signature", "key", "pin", "Passcode"]
    + [
        "Authorization",
        "Authorisation",
        "scriptText",
        "shellCommand",
        "WFCommand",
        "cmd",
        "sig",
    ],
)
def test_sensitive_names(name: str) -> None:
    assert is_sensitive_name(name)


@pytest.mark.parametrize(
    "name",
    ["AppIntentDescriptor", "description", "Subscription", "transcript", "WFKey"]
    + ["Author", "WFArticleAuthor", "WFSSHAuthenticationType", "Commander"]
    + ["WFURL", "WFSSHHost", "WFSSHUser", "city", "WFDelayTime", "WFItemType"],
)
def test_ordinary_names(name: str) -> None:
    assert not is_sensitive_name(name)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (
            "https://user:p@ss@host.example/x?q=1",
            f"https://{REDACTED}@host.example/x?q=1",
        ),
        (
            "https://host.example/?to=a@b.example",
            "https://host.example/?to=a@b.example",
        ),
        (
            "https://app.example/cb#access_token=SECRETfragment&state=1",
            f"https://app.example/cb#access_token={REDACTED}&state=1",
        ),
        (
            "https://blob.example/f?sv=2022&sig=SECRETsas",
            f"https://blob.example/f?sv=2022&sig={REDACTED}",
        ),
        (
            "https://api.example/?Api%5FKey=SECRETencoded",
            f"https://api.example/?Api%5FKey={REDACTED}",
        ),
        ("Basic dXNlcjpwYXNzd29yZA==", f"Basic {REDACTED}"),
        ("Basic Calculator", "Basic Calculator"),
        (
            "client_secret=SECRETform&grant_type=client_credentials",
            f"client_secret={REDACTED}&grant_type=client_credentials",
        ),
        ("some basic information", "some basic information"),
        ("bearer abcdefghij", f"bearer {REDACTED}"),
        (
            "https://example.com?email=a@b.example",
            "https://example.com?email=a@b.example",
        ),
        ("https://example.com/?page=2", "https://example.com/?page=2"),
    ],
)
def test_redact_text(text: str, expected: str) -> None:
    assert redact_text(text) == expected


def test_byte_values_with_credentials_are_redacted() -> None:
    blob = plistlib.dumps(
        [
            _action(
                "com.example.app.Request",
                payload=b"Authorization: Bearer SECRETbytes",
                icon=b"\x89PNG\r\n",
            )
        ]
    )
    assert parse_actions(blob)[0].parameters == {
        "payload": REDACTED,
        "icon": b"\x89PNG\r\n",
    }


def test_redacted_token_strings_drop_variable_offsets() -> None:
    url = {
        "Value": {
            "string": "https://api.example/?token=SECRETtoken&id=\ufffc",
            "attachmentsByRange": {"{41, 1}": {"Type": "ExtensionInput"}},
        },
        "WFSerializationType": "WFTextTokenString",
    }
    kept = {
        "Value": {
            "string": "Hello \ufffc",
            "attachmentsByRange": {"{6, 1}": {"Type": "ExtensionInput"}},
        },
        "WFSerializationType": "WFTextTokenString",
    }
    blob = plistlib.dumps(
        [_action("is.workflow.actions.url", WFURLActionURL=url, WFComment=kept)]
    )
    parameters = parse_actions(blob)[0].parameters
    assert parameters["WFURLActionURL"] == {
        "Value": {"string": f"https://api.example/?token={REDACTED}&id=\ufffc"},
        "WFSerializationType": "WFTextTokenString",
    }
    assert parameters["WFComment"] == kept


def test_harmless_parameters_are_unchanged() -> None:
    blob = plistlib.dumps(
        [_action("is.workflow.actions.dictionary", WFItems=_dictionary("city", "Oslo"))]
    )
    assert parse_actions(blob)[0].parameters["WFItems"] == _dictionary("city", "Oslo")


async def test_get_shortcut_returns_redacted_actions(sensitive_db: Path) -> None:
    detail = await server.get_shortcut("Morning Routine")
    assert detail["actions"]
    _assert_no_secrets(detail)


@pytest.mark.parametrize("search_in", ["actions", "both"])
async def test_action_search_cannot_probe_secret_contents(
    sensitive_db: Path, search_in: server.SearchIn
) -> None:
    for marker in MARKERS.values():
        result = await server.search_shortcuts(marker, search_in=search_in)
        assert result == {"shortcuts": []}, marker
    found = await server.search_shortcuts("runshellscript", search_in=search_in)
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


def test_allowlist_parses_comma_separated_names(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SHORTCUTS_ALLOW", " Morning Routine , Lights *,, ")
    assert get_run_allowlist() == ("Morning Routine", "Lights *")
    assert server.is_runnable("Morning Routine")
    assert server.is_runnable("Lights Off")
    assert server.is_runnable("Lights ")
    assert not server.is_runnable("morning routine")
    assert not server.is_runnable("Morning Routine 2")
    assert not server.is_runnable("Run Shell")


def test_only_star_is_a_wildcard(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SHORTCUTS_ALLOW", "What's up?,Backup [daily],Log * (.+)")
    assert server.is_runnable("What's up?")
    assert not server.is_runnable("What's upX")
    assert server.is_runnable("Backup [daily]")
    assert not server.is_runnable("Backup d")
    assert server.is_runnable("Log today (.+)")
    assert not server.is_runnable("Log today (xx)")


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
    with pytest.raises(ToolError, match="Shortcut not allowed"):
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
        assert tool.annotations.openWorldHint is False, name
