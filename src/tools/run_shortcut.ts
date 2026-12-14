import { z } from "zod";

import { getDefaultTimeoutSeconds, getRunAllowlist } from "../config.js";
import { runViaApplescript, runViaUrlScheme } from "../executor.js";
import type { McpToolResponse } from "../types.js";
import { jsonValueSchema } from "./schemas.js";

export const TOOL_NAME = "run_shortcut";

export const DESCRIPTION =
  "Run a shortcut on this Mac by its exact name. This is the only tool here with side effects: the shortcut's " +
  "actions run for real and can change data, send messages, or control devices. With wait_for_result true (the " +
  "default) it runs through the Shortcuts Events AppleScript interface and returns the shortcut's output text " +
  "and execution time; success is false when the run fails or the timeout passes, and output then holds the " +
  "error. With wait_for_result false it opens a shortcuts:// URL and returns at once: success then means only " +
  "that the Shortcuts app accepted the request, and no output comes back. Only shortcuts whose names match the " +
  "SHORTCUTS_ALLOW patterns set by the server's operator can run; any other name is refused.";

export const INPUT_SCHEMA = {
  name: z.string().describe("Exact shortcut name as shown in the Shortcuts app."),
  input: jsonValueSchema
    .nullable()
    .optional()
    .describe(
      "Input for the shortcut. A string is passed as-is; any other JSON value is passed as a JSON string.",
    ),
  wait_for_result: z
    .boolean()
    .optional()
    .describe("Wait for the shortcut to finish and return its output. Default true."),
  timeout: z
    .number()
    .int()
    .positive()
    .nullable()
    .optional()
    .describe(
      "Seconds to wait before giving up, a positive integer. Defaults to SHORTCUTS_DEFAULT_TIMEOUT (30).",
    ),
} satisfies z.ZodRawShape;

export type RunShortcutInput = z.infer<z.ZodObject<typeof INPUT_SCHEMA>>;

export type RunShortcutResult = {
  success: boolean;
  output: string | null;
  execution_time_ms: number | null;
};

const escapeRegex = (text: string): string => text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

/** Exact, case-sensitive match, where only `*` is a wildcard. */
const matches = (name: string, pattern: string): boolean => {
  if (!pattern.includes("*")) {
    return name === pattern;
  }
  return new RegExp(`^${pattern.split("*").map(escapeRegex).join(".*")}$`, "s").test(name);
};

/** Whether SHORTCUTS_ALLOW permits running the shortcut with this name. */
export const isRunnable = (name: string): boolean =>
  getRunAllowlist().some((pattern) => matches(name, pattern));

export type Executor = {
  runViaApplescript: typeof runViaApplescript;
  runViaUrlScheme: typeof runViaUrlScheme;
};

export const runShortcut = async (
  input: RunShortcutInput,
  executor: Executor = { runViaApplescript, runViaUrlScheme },
): Promise<McpToolResponse> => {
  if (!isRunnable(input.name)) {
    const advice =
      "Only shortcuts the user has allowed can run; ask the user if this one should be.";
    throw new Error(`Shortcut not allowed: ${input.name}. ${advice}`);
  }
  const timeoutValue = input.timeout ?? getDefaultTimeoutSeconds();
  const waitForResult = input.wait_for_result !== false;

  let result: RunShortcutResult;

  if (waitForResult) {
    try {
      const { output, elapsedMs, returncode } = await executor.runViaApplescript(
        input.name,
        input.input ?? null,
        timeoutValue,
      );

      result = {
        success: returncode === 0,
        output,
        execution_time_ms: elapsedMs,
      };
    } catch (error) {
      result = {
        success: false,
        output: error instanceof Error ? error.message : String(error),
        execution_time_ms: null,
      };
    }
  } else {
    try {
      await executor.runViaUrlScheme(input.name, input.input ?? null, timeoutValue);
      result = {
        success: true,
        output: null,
        execution_time_ms: null,
      };
    } catch (error) {
      result = {
        success: false,
        output: error instanceof Error ? error.message : String(error),
        execution_time_ms: null,
      };
    }
  }

  return {
    content: [{ type: "text", text: JSON.stringify(result) }],
  };
};
