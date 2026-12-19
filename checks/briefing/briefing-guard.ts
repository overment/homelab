import { lstatSync } from "node:fs";
import { join } from "node:path";
import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";

const report = "briefing.json";
const denial = `Read-only briefing: only the built-in read of ${report} is permitted.`;

function isReportRead(input: unknown): boolean {
	if (!input || typeof input !== "object" || Array.isArray(input)) return false;
	if (!("path" in input) || !Object.hasOwn(input, "path") || input.path !== report) return false;
	return Object.entries(input).every(([key, value]) => {
		if (key === "path") return true;
		if (key !== "offset" && key !== "limit") return false;
		return typeof value === "number" && Number.isSafeInteger(value) && value > 0;
	});
}

// Explicit -e only. No persisted state, approval override, or shell exceptions.
export default function briefingGuard(pi: ExtensionAPI) {
	pi.on("tool_call", (event, ctx) => {
		const blocked = { block: true, reason: denial };
		if (event?.toolName !== "read" || event.parentToolCallId !== undefined) return blocked;
		try {
			if (!isReportRead(event.input) || !pi.getActiveTools().includes("read")) return blocked;
			// An extension can replace a built-in without changing its name.
			const readers = pi.getAllTools().filter((tool) => tool.name === "read");
			const source = readers[0]?.sourceInfo;
			if (readers.length !== 1 || source?.source !== "builtin" || source.path !== "builtin:read") return blocked;

			const file = lstatSync(join(ctx.cwd, report));
			if (file.isFile() && file.nlink === 1) return undefined;
		} catch {
			// Missing report, invalid input or unavailable provenance: never fall through.
		}
		return blocked;
	});

	pi.on("user_bash", () => ({
		result: { output: denial, exitCode: 1, cancelled: false, truncated: false },
	}));

	pi.on("session_before_switch", () => ({ cancel: true }));
	pi.on("session_before_fork", () => ({ cancel: true }));
	pi.on("session_start", (_event, ctx) => {
		pi.setActiveTools(pi.getActiveTools().filter((name) => name === "read"));
		if (ctx.hasUI) ctx.ui.setStatus("briefing-guard", `READ-ONLY BRIEFING | ${report} only`);
	});
}
