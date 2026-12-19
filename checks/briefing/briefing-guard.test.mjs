import assert from "node:assert/strict";
import { linkSync, mkdirSync, mkdtempSync, rmSync, symlinkSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import test from "node:test";
import briefingGuard from "./briefing-guard.ts";

const builtin = { name: "read", sourceInfo: { source: "builtin", path: "builtin:read" } };
const report = { path: "briefing.json" };

function fixture(t, active = ["read", "bash", "write", "delegate"]) {
	const cwd = mkdtempSync(join(process.cwd(), ".briefing-test-"));
	t.after(() => rmSync(cwd, { recursive: true, force: true }));
	const hooks = new Map();
	const pi = {
		on: (name, handler) => hooks.set(name, handler),
		getAllTools: () => [builtin],
		getActiveTools: () => active,
		setActiveTools: (names) => { active = names; },
	};
	briefingGuard(pi);
	const emit = (type, event, ctx = {}) => hooks.get(type)({ type, ...event }, { cwd, hasUI: false, ...ctx });
	const call = (toolName, input, extra = {}) => emit("tool_call", { toolCallId: "test", toolName, input, ...extra });
	return { pi, call, emit, cwd, path: join(cwd, report.path) };
}

test("shows scope on startup, cancels switch and fork, and never enables a disabled tool", (t) => {
	const { emit, pi } = fixture(t);
	let status;
	const ui = { setStatus: (key, text) => { status = [key, text]; } };
	emit("session_start", { reason: "startup" }, { hasUI: true, ui });
	assert.deepEqual(status, ["briefing-guard", "READ-ONLY BRIEFING | briefing.json only"]);
	assert.deepEqual(pi.getActiveTools(), ["read"]);
	for (const reason of ["new", "resume"]) assert.deepEqual(emit("session_before_switch", { reason }), { cancel: true });
	for (const position of ["before", "at"]) assert.deepEqual(emit("session_before_fork", { position }), { cancel: true });
	pi.setActiveTools(["bash"]);
	emit("session_start", { reason: "reload" });
	assert.deepEqual(pi.getActiveTools(), []);
});

test("allows only direct built-in reads of the local report, including pagination", (t) => {
	const { call, path, pi } = fixture(t);
	writeFileSync(path, '{"open":1}\n');
	assert.equal(call("read", report), undefined);
	assert.equal(call("read", { ...report, offset: 1, limit: 25 }), undefined);
	assert.equal(call("read", report, { parentToolCallId: "outer" }).block, true);
	for (const input of [null, {}, { path }, { path: "../briefing.json" }, { path: "@briefing.json" },
		{ path: "other.json" }, { ...report, command: "unused" }, { ...report, limit: -1 }, { ...report, offset: 0.5 }]) {
		assert.equal(call("read", input).block, true);
	}
	pi.setActiveTools([]);
	assert.equal(call("read", report).block, true);
});

test("denies missing, linked, and non-regular reports", (t) => {
	const { call, path, cwd } = fixture(t);
	assert.equal(call("read", report).block, true);
	const other = join(cwd, "other.json");
	writeFileSync(other, "{}");
	for (const link of [symlinkSync, linkSync]) {
		link(other, path);
		assert.equal(call("read", report).block, true);
		rmSync(path);
	}
	mkdirSync(path);
	assert.equal(call("read", report).block, true);
});

test("rechecks provenance and denies overrides, ambiguity, and metadata errors", (t) => {
	const { call, pi, path } = fixture(t);
	writeFileSync(path, "{}");
	const custom = { name: "read", sourceInfo: { source: "sdk", path: "builtin:read" } };
	for (const tools of [[], [custom], [builtin, custom], [{ name: "read" }],
		[{ name: "read", sourceInfo: { source: "builtin", path: "builtin:other" } }]]) {
		pi.getAllTools = () => tools;
		assert.equal(call("read", report).block, true);
	}
	pi.getAllTools = () => { throw new Error("metadata unavailable"); };
	assert.equal(call("read", report).block, true);
});

test("denies contact, mutations, delegation and unknown calls even without UI; never executes command strings", (t) => {
	const { call } = fixture(t);
	for (const command of [
		"gh pr edit 42 --add-reviewer example-user",
		"gh pr edit 42 --add-assignee example-user",
		"gh pr comment 42 --body '@example-user please review'",
		"gh api --method POST repos/example/project/pulls/42/requested_reviewers -f reviewers[]=example-user",
		"gh pr view 42 --json number", "printf ok && gh pr comment 42 --body test",
	]) {
		const result = call("bash", { command });
		assert.equal(result.block, true);
		assert.equal(result.reason.includes(command), false);
	}
	for (const [name, input] of [
		["write", { ...report, content: "{}" }], ["edit", { ...report, edits: [] }],
		["powershell", { command: "gh pr edit 42 --add-assignee example-user" }],
		["mcp__github__add_issue_comment", { issue_number: 42, body: "@example-user" }],
		["send_message", { text: "please review", isMember: true }],
		["delegate", { task: "Ask for review" }], ["subagent", { task: "Assign this" }],
		["codemode", { code: "tools.send_message({})" }], ["tool_search", { query: "send" }],
		["ls", {}], ["future_tool", { readOnlyHint: true }], [undefined, null],
	]) assert.equal(call(name, input).block, true, name);
});

test("returns a completed failure for both ! and !!, not a local execution fallback", (t) => {
	const { emit } = fixture(t);
	for (const excludeFromContext of [false, true]) {
		const command = "gh pr comment 42 --body test";
		const response = emit("user_bash", { command, excludeFromContext });
		assert.equal(response.operations, undefined);
		assert.equal(response.result.exitCode, 1);
		assert.equal(response.result.output.includes(command), false);
		assert.equal(response.result.cancelled, false);
		assert.equal(response.result.truncated, false);
	}
});
