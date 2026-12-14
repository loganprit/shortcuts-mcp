import type { JsonValue } from "./types.js";

export const REDACTED = "[redacted]";

// A name is compared after lowercasing and dropping everything but letters and
// digits, so "API Key", "api_key" and "X-Api-Key" all read as "apikey".
//
// Substrings that mark a name as sensitive in any action, including
// third-party App Intents whose parameter names can't be listed ahead of time.
const SENSITIVE_NAME_PARTS = [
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
];
// Whole names that are sensitive but too short or generic to match as parts:
// request bodies, SSH keys, and dictionary entries such as "key" or "pin".
const SENSITIVE_NAMES = new Set([
  "key",
  "pin",
  "sig",
  "code",
  "pass",
  "cmd",
  "wfsshkey",
  "wfjsonvalues",
  "wfformvalues",
]);
// Script bodies and commands: Script (shell, AppleScript), WFJavaScript,
// WFSSHScript, scriptText, shellCommand. "script" is matched only at either
// end, so AppIntentDescriptor and description are kept.
const SCRIPT_WORD = "script";
const NOT_SCRIPTS = ["transcript"];
const COMMAND_SUFFIXES = ["command", "commands"];
// Names that contain a sensitive part but only say how something is
// authenticated, not the secret itself.
const NOT_SENSITIVE = new Set(["wfsshauthenticationtype"]);
// "author" (WFArticleAuthor) contains "auth"; "authorization" and
// "authorisation" must still match.
const AUTHOR = /author(?!i[sz])/g;
// Dictionary-like items store the name and the value as siblings, so the value's
// own key ("WFValue") says nothing; the name decides.
const NAME_VALUE_PAIRS: Array<[string, string]> = [
  ["WFKey", "WFValue"],
  ["WFDictionaryKey", "WFDictionaryValue"],
];

const CREDENTIAL = /\b(bearer|basic)\s+([A-Za-z0-9._~+/=-]+)/gi;
// Encoded credentials have a digit, padding or symbol, or mixed case, at any
// length ("Basic dTpw", "Bearer abc123"). Plain words ("Basic Calculator",
// "bearer of", "Bearer Token") have none of these.
const ENCODED = /[0-9=+/]|.[A-Z]/;
// A plain-word bearer token this long is still taken as a credential.
const MIN_PLAIN_BEARER = 8;

const isCredential = (scheme: string, credential: string): boolean =>
  ENCODED.test(credential) ||
  (scheme.toLowerCase() === "bearer" && credential.length >= MIN_PLAIN_BEARER);
// User info runs to the last "@" before the path, query or fragment, so a
// password that contains "@" is hidden whole.
const URL_USERINFO = /\b([a-z][a-z0-9+.-]*:\/\/)[^/\s?#]+@/gi;
// Query, fragment and form-body parameters, such as ?api_key=,
// #access_token= or a body that starts with client_secret=.
const QUERY_PARAMETER = /(^|[?&#;])([^=&#;?/\s]+)=([^&#;\s]*)/g;

const normalized = (name: string): string => name.toLowerCase().replace(/[^a-z0-9]/g, "");

const decodeName = (name: string): string => {
  try {
    return decodeURIComponent(name);
  } catch {
    return name;
  }
};

/** Whether a parameter key or dictionary entry name may label a secret. */
export const isSensitiveName = (name: string): boolean => {
  let normal = normalized(name);
  if (normal.length === 0 || NOT_SENSITIVE.has(normal)) {
    return false;
  }
  if (SENSITIVE_NAMES.has(normal) || COMMAND_SUFFIXES.some((suffix) => normal.endsWith(suffix))) {
    return true;
  }
  if (
    normal.startsWith(SCRIPT_WORD) ||
    (normal.endsWith(SCRIPT_WORD) && !NOT_SCRIPTS.some((word) => normal.endsWith(word)))
  ) {
    return true;
  }
  normal = normal.replace(AUTHOR, "");
  return SENSITIVE_NAME_PARTS.some((part) => normal.includes(part));
};

/**
 * Redact secrets recognizable by shape in free text: bearer and basic
 * credentials, URL user info, and URL query parameters with sensitive names.
 */
export const redactText = (text: string): string =>
  text
    .replace(CREDENTIAL, (match: string, scheme: string, credential: string) =>
      isCredential(scheme, credential) ? `${scheme} ${REDACTED}` : match,
    )
    .replace(URL_USERINFO, (_match: string, scheme: string) => `${scheme}${REDACTED}@`)
    .replace(QUERY_PARAMETER, (match: string, separator: string, name: string) =>
      isSensitiveName(decodeName(name)) ? `${separator}${name}=${REDACTED}` : match,
    );

const isRecord = (value: JsonValue): value is { [key: string]: JsonValue } =>
  typeof value === "object" && value !== null && !Array.isArray(value);

/** The name of a dictionary item, stored as a plain or token string. */
const itemName = (value: JsonValue | undefined): string => {
  if (typeof value === "string") {
    return value;
  }
  if (value !== undefined && isRecord(value)) {
    const inner = value.Value;
    if (inner !== undefined && isRecord(inner) && typeof inner.string === "string") {
      return inner.string;
    }
  }
  return "";
};

/**
 * Return a copy of action parameters with secrets replaced by REDACTED.
 *
 * A value is replaced when its key is sensitive, or when it is the value half
 * of a dictionary item whose name is (an "Authorization" entry in a Dictionary
 * action, for example). Booleans are kept, since they can't hold a secret.
 * Remaining strings go through redactText. A token string whose text changed
 * loses its attachmentsByRange, since the variable offsets no longer line up.
 */
export const redactParameters = (value: JsonValue): JsonValue => {
  if (Array.isArray(value)) {
    return value.map((item) => redactParameters(item));
  }
  if (typeof value === "string") {
    return redactText(value);
  }
  if (!isRecord(value)) {
    return value;
  }

  const hidden = new Set(
    NAME_VALUE_PAIRS.filter(
      ([nameKey, valueKey]) => valueKey in value && isSensitiveName(itemName(value[nameKey])),
    ).map(([, valueKey]) => valueKey),
  );
  const textChanged = typeof value.string === "string" && redactText(value.string) !== value.string;
  const redacted: { [key: string]: JsonValue } = {};
  for (const [key, item] of Object.entries(value)) {
    if (textChanged && key === "attachmentsByRange") {
      continue;
    }
    redacted[key] =
      typeof item !== "boolean" && (hidden.has(key) || isSensitiveName(key))
        ? REDACTED
        : redactParameters(item);
  }
  return redacted;
};
