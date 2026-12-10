from __future__ import annotations

import plistlib
from typing import cast

from .models import ShortcutAction

REDACTED = "[redacted]"

# Substrings that mark a parameter key as sensitive, in any action. They cover
# Run Shell Script, Run AppleScript and JavaScript bodies, Run Script Over SSH
# passwords, Get Contents of URL headers, and third-party App Intents whose
# parameter names can't be listed ahead of time.
SENSITIVE_KEY_PARTS = (
    "password",
    "passwd",
    "passphrase",
    "secret",
    "token",
    "apikey",
    "api_key",
    "api-key",
    "privatekey",
    "private_key",
    "credential",
    "cookie",
    "header",
    "authorization",
    "script",
)
# Whole keys that hold request bodies or keys without a telling substring.
SENSITIVE_KEYS = frozenset({"wfsshkey", "wfjsonvalues", "wfformvalues"})


def _is_sensitive_key(key: str) -> bool:
    lowered = key.lower()
    return lowered in SENSITIVE_KEYS or any(
        part in lowered for part in SENSITIVE_KEY_PARTS
    )


def _item_key_text(value: object) -> str:
    """The name of a Shortcuts dictionary item, stored as a plain or token string."""
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        inner = cast(dict[object, object], value).get("Value")
        if isinstance(inner, dict):
            text = cast(dict[object, object], inner).get("string")
            if isinstance(text, str):
                return text
    return ""


def redact_parameters(value: object) -> object:
    """Replace sensitive values, at any depth, with REDACTED.

    A value is sensitive when its key is, or when it is the WFValue of a
    dictionary item whose WFKey names something sensitive (an "Authorization"
    entry in a Dictionary action, for example).
    """
    if isinstance(value, dict):
        mapping = {
            str(key): item for key, item in cast(dict[object, object], value).items()
        }
        sensitive_item = "WFValue" in mapping and _is_sensitive_key(
            _item_key_text(mapping.get("WFKey"))
        )
        return {
            key: REDACTED
            if _is_sensitive_key(key) or (sensitive_item and key == "WFValue")
            else redact_parameters(item)
            for key, item in mapping.items()
        }
    if isinstance(value, list):
        return [redact_parameters(item) for item in cast(list[object], value)]
    return value


def _string_key_dict(value: dict[object, object]) -> dict[str, object]:
    return {str(key): item for key, item in value.items()}


def parse_actions(data: bytes) -> list[ShortcutAction]:
    """Parse a Shortcuts actions plist blob into structured actions.

    The ZDATA column stores actions as a list directly (not wrapped in a dict).
    Sensitive parameter values are redacted, so no caller (the read tools, the
    action search, or the library examples) sees passwords, headers or scripts.
    """
    try:
        plist: object = plistlib.loads(data)
    except (ValueError, plistlib.InvalidFileException):
        return []

    # Handle both formats: direct list or wrapped in dict
    raw_actions: list[dict[str, object]] = []
    if isinstance(plist, list):
        for item in cast(list[object], plist):
            if isinstance(item, dict):
                raw_actions.append(_string_key_dict(cast(dict[object, object], item)))
    elif isinstance(plist, dict):
        plist_dict = _string_key_dict(cast(dict[object, object], plist))
        possible_actions = plist_dict.get("WFWorkflowActions", [])
        if isinstance(possible_actions, list):
            for item in cast(list[object], possible_actions):
                if isinstance(item, dict):
                    raw_actions.append(
                        _string_key_dict(cast(dict[object, object], item))
                    )
    else:
        return []

    actions: list[ShortcutAction] = []
    for item in raw_actions:
        identifier = item.get("WFWorkflowActionIdentifier")
        if not isinstance(identifier, str) or not identifier:
            continue
        raw_parameters = item.get("WFWorkflowActionParameters", {})
        parameters: dict[str, object] = {}
        redacted = redact_parameters(raw_parameters)
        if isinstance(redacted, dict):
            parameters = cast(dict[str, object], redacted)
        actions.append(ShortcutAction(identifier=identifier, parameters=parameters))
    return actions


def parse_input_types(data: bytes) -> list[str] | None:
    """Extract input type classes from a Shortcuts actions plist blob.

    Note: Input types may not be present in the ZDATA blob format.
    """
    try:
        plist: object = plistlib.loads(data)
    except (ValueError, plistlib.InvalidFileException):
        return None

    if isinstance(plist, dict):
        plist_dict = _string_key_dict(cast(dict[object, object], plist))
        input_types = plist_dict.get("WFWorkflowInputContentItemClasses")
        if isinstance(input_types, list):
            return [str(item) for item in cast(list[object], input_types)]

    return None


def action_types(actions: list[ShortcutAction]) -> list[str]:
    seen: set[str] = set()
    ordered: list[str] = []
    for action in actions:
        if action.identifier in seen:
            continue
        seen.add(action.identifier)
        ordered.append(action.identifier)
    return ordered


def action_search_blob(actions: list[ShortcutAction]) -> str:
    """Create a search-friendly string for action identifiers + parameters."""
    parts: list[str] = []
    for action in actions:
        parts.append(action.identifier)
        if action.parameters:
            parts.append(str(action.parameters))
    return " ".join(parts)
