const EXTRA_HEADER = `Additional instructions from the operator — follow these for style, speakers, language, and layout. Still transcribe the full audio unless they explicitly ask otherwise.`;

/**
 * Compose the system prompt from a required core + optional extra block.
 *
 * @param {string} core
 * @param {string} [extra]
 */
export function composePrompt(core, extra) {
  const base = String(core ?? "").trim();
  if (!base) throw new Error("Core prompt is empty");

  const addition = String(extra ?? "").trim();
  if (!addition) return base;

  return `${base}\n\n---\n\n${EXTRA_HEADER}\n\n${addition}`;
}

/**
 * Build the optional extra block from CLI flags / files.
 *
 * @param {{
 *   prompt?: string | null,
 *   promptFileText?: string | null,
 *   speakers?: string[] | null,
 *   lang?: string | null,
 *   timestamps?: boolean,
 *   verbatim?: boolean,
 * }} opts
 */
export function buildExtra(opts = {}) {
  const parts = [];

  const speakers = normalizeSpeakers(opts.speakers);
  if (speakers.length) {
    const list = speakers.map((name) => `"${name}"`).join(", ");
    parts.push(
      `Identify speakers and label turns with these names in order of first appearance: ${list}. If more voices appear, continue as Speaker N.`
    );
  }

  if (opts.lang) {
    parts.push(
      `The audio is primarily in ${opts.lang}. Transcribe in that language. Do not translate.`
    );
  }

  if (opts.timestamps) {
    parts.push(
      "Prefix every speaker turn (or every paragraph if there is a single speaker) with a `[HH:MM:SS]` timestamp from the start of the audio."
    );
  }

  if (opts.verbatim) {
    parts.push(
      "Do not clean up. Keep fillers, false starts, repetitions, and informal grammar."
    );
  }

  const fromFile = String(opts.promptFileText ?? "").trim();
  if (fromFile) parts.push(fromFile);

  const fromFlag = String(opts.prompt ?? "").trim();
  if (fromFlag) parts.push(fromFlag);

  return parts.join("\n\n");
}

export function normalizeSpeakers(value) {
  if (!value) return [];
  const raw = Array.isArray(value) ? value.join(",") : String(value);
  return raw
    .split(/[,;|]/)
    .map((name) => name.trim())
    .filter(Boolean);
}
