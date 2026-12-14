import { McpServer } from "@modelcontextprotocol/sdk/server/mcp.js";
import { StdioServerTransport } from "@modelcontextprotocol/sdk/server/stdio.js";

import {
  DESCRIPTION as GET_AVAILABLE_ACTIONS_DESCRIPTION,
  INPUT_SCHEMA as GET_AVAILABLE_ACTIONS_INPUT_SCHEMA,
  TOOL_NAME as GET_AVAILABLE_ACTIONS_NAME,
  getAvailableActions,
} from "./tools/get_available_actions.js";
import {
  DESCRIPTION as GET_FOLDERS_DESCRIPTION,
  INPUT_SCHEMA as GET_FOLDERS_INPUT_SCHEMA,
  TOOL_NAME as GET_FOLDERS_NAME,
  getFolders,
} from "./tools/get_folders.js";
import {
  DESCRIPTION as GET_SHORTCUT_DESCRIPTION,
  INPUT_SCHEMA as GET_SHORTCUT_INPUT_SCHEMA,
  TOOL_NAME as GET_SHORTCUT_NAME,
  getShortcut,
} from "./tools/get_shortcut.js";
import {
  DESCRIPTION as LIST_SHORTCUTS_DESCRIPTION,
  INPUT_SCHEMA as LIST_SHORTCUTS_INPUT_SCHEMA,
  TOOL_NAME as LIST_SHORTCUTS_NAME,
  listShortcuts,
} from "./tools/list_shortcuts.js";
import {
  DESCRIPTION as RUN_SHORTCUT_DESCRIPTION,
  INPUT_SCHEMA as RUN_SHORTCUT_INPUT_SCHEMA,
  TOOL_NAME as RUN_SHORTCUT_NAME,
  runShortcut,
} from "./tools/run_shortcut.js";
import {
  DESCRIPTION as SEARCH_SHORTCUTS_DESCRIPTION,
  INPUT_SCHEMA as SEARCH_SHORTCUTS_INPUT_SCHEMA,
  TOOL_NAME as SEARCH_SHORTCUTS_NAME,
  searchShortcuts,
} from "./tools/search_shortcuts.js";

const SERVER_NAME = "Shortcuts MCP";
const SERVER_VERSION = "0.0.0";

const READ_ONLY = { readOnlyHint: true, openWorldHint: false } as const;

export const createServer = (): McpServer => {
  const server = new McpServer({ name: SERVER_NAME, version: SERVER_VERSION });

  server.registerTool(
    LIST_SHORTCUTS_NAME,
    {
      description: LIST_SHORTCUTS_DESCRIPTION,
      inputSchema: LIST_SHORTCUTS_INPUT_SCHEMA,
      annotations: READ_ONLY,
    },
    listShortcuts,
  );
  server.registerTool(
    GET_SHORTCUT_NAME,
    {
      description: GET_SHORTCUT_DESCRIPTION,
      inputSchema: GET_SHORTCUT_INPUT_SCHEMA,
      annotations: READ_ONLY,
    },
    getShortcut,
  );
  server.registerTool(
    SEARCH_SHORTCUTS_NAME,
    {
      description: SEARCH_SHORTCUTS_DESCRIPTION,
      inputSchema: SEARCH_SHORTCUTS_INPUT_SCHEMA,
      annotations: READ_ONLY,
    },
    searchShortcuts,
  );
  server.registerTool(
    GET_FOLDERS_NAME,
    {
      description: GET_FOLDERS_DESCRIPTION,
      inputSchema: GET_FOLDERS_INPUT_SCHEMA,
      annotations: READ_ONLY,
    },
    getFolders,
  );
  server.registerTool(
    GET_AVAILABLE_ACTIONS_NAME,
    {
      description: GET_AVAILABLE_ACTIONS_DESCRIPTION,
      inputSchema: GET_AVAILABLE_ACTIONS_INPUT_SCHEMA,
      annotations: READ_ONLY,
    },
    getAvailableActions,
  );
  server.registerTool(
    RUN_SHORTCUT_NAME,
    {
      description: RUN_SHORTCUT_DESCRIPTION,
      inputSchema: RUN_SHORTCUT_INPUT_SCHEMA,
      annotations: { readOnlyHint: false, destructiveHint: true, openWorldHint: true },
    },
    (input) => runShortcut(input),
  );

  return server;
};

export const startServer = async (): Promise<McpServer> => {
  const server = createServer();
  const transport = new StdioServerTransport();
  await server.connect(transport);
  return server;
};
