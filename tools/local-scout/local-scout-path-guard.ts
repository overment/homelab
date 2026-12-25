import { existsSync, realpathSync } from "node:fs";
import { homedir } from "node:os";
import { dirname, isAbsolute, join, relative, resolve, sep } from "node:path";

const ALLOWED_TOOLS = new Set(["read", "grep", "find", "ls"]);

function canonicalizePath(targetPath: string): string {
  const absolute = resolve(targetPath);
  let cursor = absolute;
  const missing: string[] = [];
  while (!existsSync(cursor)) {
    const parent = dirname(cursor);
    if (parent === cursor) {
      return absolute;
    }
    missing.unshift(relative(parent, cursor));
    cursor = parent;
  }
  const realBase = realpathSync(cursor);
  return missing.length ? join(realBase, ...missing) : realBase;
}

// The installer fills this list from extraFolders in the config. Empty means only the folder where Pi started.
const EXTRA_FOLDERS: readonly string[] = [];

const isWithin = (path: string, folder: string) => path === folder || path.startsWith(folder + sep);
const expandHome = (path: string) => (path === "~" || path.startsWith("~/") ? join(homedir(), path.slice(1)) : path);

export function resolveScopedPath(
  startDir: string,
  rawPath: unknown,
  extraFolders: readonly string[] = EXTRA_FOLDERS,
): { ok: true; path: string } | { ok: false; reason: string } {
  const start = canonicalizePath(startDir);
  const home = canonicalizePath(homedir());
  const folders = [start, ...extraFolders.map((folder) => canonicalizePath(expandHome(folder)))].filter(
    (folder) => folder !== sep && !isWithin(home, folder),
  );
  if (rawPath !== undefined && rawPath !== null && typeof rawPath !== "string") {
    return { ok: false, reason: "Path must be a string." };
  }
  const trimmed = (rawPath ?? "").trim();
  const wanted = expandHome(trimmed.startsWith("@") ? trimmed.slice(1) : trimmed);
  if (wanted.includes("\0")) {
    return { ok: false, reason: "Null bytes are not allowed in paths." };
  }
  let path: string;
  try {
    path = canonicalizePath(isAbsolute(wanted) ? wanted : resolve(start, wanted));
  } catch {
    return { ok: false, reason: "Target path could not be resolved safely." };
  }
  if (folders.some((folder) => isWithin(path, folder))) {
    return { ok: true, path };
  }
  const allowed = folders.length ? folders.join(", ") : "none; start Pi inside a repository";
  return { ok: false, reason: `Path "${trimmed}" is outside the folders a scout may read: ${allowed}.` };
}

type ToolCallEvent = {
  toolName: string;
  input?: Record<string, unknown>;
};

type ExtensionContext = {
  cwd?: string;
};

type PiExtensionApi = {
  on(
    event: "tool_call",
    handler: (
      event: ToolCallEvent,
      ctx: ExtensionContext,
    ) => { block: true; reason: string } | undefined | Promise<{ block: true; reason: string } | undefined>,
  ): void;
};

export default function localScoutPathGuard(pi: PiExtensionApi): void {
  pi.on("tool_call", (event, ctx) => {
    if (!ALLOWED_TOOLS.has(event.toolName)) {
      return {
        block: true,
        reason: `local-scout only allows read-only tools (${Array.from(ALLOWED_TOOLS).join(", ")}).`,
      };
    }
    const rootDir = ctx?.cwd || process.cwd();
    const check = resolveScopedPath(rootDir, event.input?.path);
    if (!check.ok) {
      return { block: true, reason: check.reason };
    }
    // Pi expands file:// URLs, tildes and Unicode spaces itself. Hand it the checked path, not the raw text.
    event.input ??= {};
    event.input.path = check.path;
    return undefined;
  });
}
