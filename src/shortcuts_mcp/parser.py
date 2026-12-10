from __future__ import annotations

import plistlib
import re
from typing import cast
from urllib.parse import unquote

from .models import ShortcutAction

REDACTED = "[redacted]"

# A name is compared after lowercasing and dropping everything but letters and
# digits, so "API Key", "api_key" and "X-Api-Key" all read as "apikey".
#
# Substrings that mark a name as sensitive in any action, including
# third-party App Intents whose parameter names can't be listed ahead of time.
SENSITIVE_NAME_PARTS = (
    "password",
    "passwd",
    "passphrase",
    "passcode",
    "pwd",
    "secret",
    "token",
    "apikey",
    "accesskey",
    "privatekey",
    "credential",
    "cookie",
    "header",
    "auth",
    "bearer",
    "session",
    "signature",
    "jwt",
)
# Whole names that are sensitive but too short or generic to match as parts:
# request bodies, SSH keys, and dictionary entries such as "key" or "pin".
SENSITIVE_NAMES = frozenset(
    {
        "key",
        "pin",
        "sig",
        "code",
        "pass",
        "cmd",
        "wfsshkey",
        "wfjsonvalues",
        "wfformvalues",
    }
)
# Script bodies and commands: Script (shell, AppleScript), WFJavaScript,
# WFSSHScript, scriptText, shellCommand. "script" is matched only at either
# end, so AppIntentDescriptor and description are kept.
SCRIPT_WORD = "script"
NOT_SCRIPTS = ("transcript",)
COMMAND_SUFFIXES = ("command", "commands")
# Names that contain a sensitive part but only say how something is
# authenticated, not the secret itself.
NOT_SENSITIVE = frozenset({"wfsshauthenticationtype"})
# "author" (WFArticleAuthor) contains "auth"; "authorization" and
# "authorisation" must still match.
_AUTHOR = re.compile(r"author(?!i[sz])")
# Dictionary-like items store the name and the value as siblings, so the value's
# own key ("WFValue") says nothing; the name decides.
NAME_VALUE_PAIRS = (("WFKey", "WFValue"), ("WFDictionaryKey", "WFDictionaryValue"))

_CREDENTIAL = re.compile(r"(?i)\b(bearer|basic)\s+([A-Za-z0-9._~+/=-]{8,})")
# Base64 credentials have a digit, padding or symbol, or mixed case. Plain words
# ("Basic Calculator", "basic information") have none of these.
_ENCODED = re.compile(r"[0-9=+/]|.[A-Z]")
# User info runs to the last "@" before the path, query or fragment, so a
# password that contains "@" is hidden whole.
_URL_USERINFO = re.compile(r"(?i)\b([a-z][a-z0-9+.-]*://)[^/\s?#]+@")
# Query, fragment and form-body parameters, such as ?api_key=,
# #access_token= or a body that starts with client_secret=.
_QUERY_PARAMETER = re.compile(r"(^|[?&#;])([^=&#;?/\s]+)=([^&#;\s]*)")


def _normalized(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.lower())


def is_sensitive_name(name: str) -> bool:
    """Whether a parameter key or dictionary entry name may label a secret."""
    normal = _normalized(name)
    if not normal or normal in NOT_SENSITIVE:
        return False
    if normal in SENSITIVE_NAMES or normal.endswith(COMMAND_SUFFIXES):
        return True
    if normal.startswith(SCRIPT_WORD) or (
        normal.endswith(SCRIPT_WORD) and not normal.endswith(NOT_SCRIPTS)
    ):
        return True
    normal = _AUTHOR.sub("", normal)
    return any(part in normal for part in SENSITIVE_NAME_PARTS)


def _redact_credential(match: re.Match[str]) -> str:
    scheme, credential = match.groups()
    if scheme.lower() == "basic" and not _ENCODED.search(credential):
        return match.group(0)
    return f"{scheme} {REDACTED}"


def _redact_query_parameter(match: re.Match[str]) -> str:
    separator, name, _ = match.groups()
    if is_sensitive_name(unquote(name)):
        return f"{separator}{name}={REDACTED}"
    return match.group(0)


def redact_text(text: str) -> str:
    """Redact secrets recognizable by shape in free text: bearer and basic
    credentials, URL user info, and URL query parameters with sensitive names."""
    text = _CREDENTIAL.sub(_redact_credential, text)
    text = _URL_USERINFO.sub(lambda m: f"{m.group(1)}{REDACTED}@", text)
    return _QUERY_PARAMETER.sub(_redact_query_parameter, text)


def _item_name(value: object) -> str:
    """The name of a dictionary item, stored as a plain or token string."""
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
    """Return a copy of action parameters with secrets replaced by REDACTED.

    A value is replaced when its key is sensitive, or when it is the value half
    of a dictionary item whose name is (an "Authorization" entry in a
    Dictionary action, for example). Booleans are kept, since they can't hold
    a secret. Remaining strings go through redact_text. A token string whose
    text changed loses its attachmentsByRange, since the variable offsets no
    longer line up.
    """
    if isinstance(value, dict):
        mapping = {
            str(key): item for key, item in cast(dict[object, object], value).items()
        }
        hidden = {
            value_key
            for name_key, value_key in NAME_VALUE_PAIRS
            if value_key in mapping
            and is_sensitive_name(_item_name(mapping.get(name_key)))
        }
        redacted = {
            key: REDACTED
            if not isinstance(item, bool) and (key in hidden or is_sensitive_name(key))
            else redact_parameters(item)
            for key, item in mapping.items()
        }
        if redacted.get("string") != mapping.get("string"):
            redacted.pop("attachmentsByRange", None)
        return redacted
    if isinstance(value, list):
        return [redact_parameters(item) for item in cast(list[object], value)]
    if isinstance(value, str):
        return redact_text(value)
    if isinstance(value, bytes):
        try:
            text = value.decode()
        except UnicodeDecodeError:
            return value
        return REDACTED if redact_text(text) != text else value
    return value


def _string_key_dict(value: dict[object, object]) -> dict[str, object]:
    return {str(key): item for key, item in value.items()}


def parse_actions(data: bytes) -> list[ShortcutAction]:
    """Parse a Shortcuts actions plist blob into structured actions.

    The ZDATA column stores actions as a list directly (not wrapped in a dict).
    Parameters go through redact_parameters, so no caller (the read tools, the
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
