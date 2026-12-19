export function ports(output: string) {
  const rows = new Map<string, { pid: number; name: string; address: string; port: number }>();
  let pid = 0;
  let name = '';
  for (const line of output.split('\n')) {
    if (line.startsWith('p')) { pid = Number(line.slice(1)); name = ''; }
    if (line.startsWith('c')) name = line.slice(1);
    if (!line.startsWith('n') || !name || !Number.isInteger(pid) || pid <= 0) continue;
    const address = line.slice(1);
    const port = Number(address.match(/:(\d+)$/)?.[1]);
    if (port > 0 && port <= 65535) rows.set(`${pid}/${address}`, { pid, name, address, port });
  }
  return [...rows.values()].sort((a, b) => a.port - b.port);
}

export function timestamp(text: string, now = Date.now()) {
  const query = text.trim();
  let time = now;
  if (/^-?\d+(\.\d+)?$/.test(query)) {
    time = Number(query) * (Math.abs(Number(query)) < 1e11 ? 1000 : 1);
  } else if (query) {
    time = Date.parse(query);
  }
  const date = new Date(time);
  if (Number.isNaN(date.valueOf())) return [];
  return [
    ['Local', date.toLocaleString()], ['UTC', date.toISOString()],
    ['Seconds', String(date.valueOf() / 1000)], ['Milliseconds', String(date.valueOf())],
  ];
}

// Validate first, then change whitespace only: preserve large IDs and duplicate keys exactly.
export function formatJSON(raw: string, compact = false) {
  JSON.parse(raw);
  let depth = 0;
  let previous = '';
  let output = '';
  const newline = () => compact ? '' : '\n' + '  '.repeat(depth);
  for (const part of raw.match(/"(?:\\.|[^"\\])*"|[^\s"{}\[\],:]+|[{}\[\],:]/g) ?? []) {
    const closing = part === '}' || part === ']';
    const opening = previous === '{' || previous === '[';
    if (closing) depth--;
    if (opening !== closing || previous === ',') output += newline();
    if (part === '{' || part === '[') depth++;
    output += part === ':' && !compact ? ': ' : part;
    previous = part;
  }
  return output;
}
