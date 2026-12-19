import { isDeepStrictEqual } from 'node:util';

// JSON.parse checks the grammar, but loses duplicate keys and the spelling of
// unchanged fields. Walk the valid tokens once to keep their source ranges.
export function document(text, checkNumber) {
  const value = JSON.parse(text);
  const tokens = [...text.matchAll(/"(?:[^"\\]|\\.)*"|[{}[\]]|[^\s"{}[\],:]+/g)];
  const ranges = new WeakMap();
  let cursor = 0;

  function visit(item) {
    const part = tokens[cursor++];
    if (typeof item === 'number') checkNumber?.(part[0]);
    if (part[0] !== '[' && part[0] !== '{') return part.index + part[0].length;
    const array = part[0] === '[';
    // An earlier occurrence of a duplicate can have a different type.
    if (!item || typeof item !== 'object' || array !== Array.isArray(item)) throw new SyntaxError('duplicate key');
    const members = new Map();
    while (tokens[cursor][0] !== (array ? ']' : '}')) {
      const start = tokens[cursor].index;
      const key = array ? members.size : JSON.parse(tokens[cursor++][0]);
      if (members.has(key)) throw new SyntaxError('duplicate key');
      const body = tokens[cursor].index;
      const end = visit(item[key]);
      members.set(key, { start, body, end });
    }
    const end = tokens[cursor++].index + 1;
    ranges.set(item, { start: part.index, members, end });
    return end;
  }
  visit(value);

  // The only arrays we edit are lists of repository names or grants by id.
  // Reuse each surviving member verbatim, including its key and colon.
  function render(before, after, start, end) {
    if (isDeepStrictEqual(before, after)) return text.slice(start, end);
    if (!ranges.has(before)) return JSON.stringify(after);
    const { members } = ranges.get(before);
    const array = Array.isArray(before);
    const identity = entry => typeof entry === 'string' ? entry : entry.id;
    const pending = array ? new Map(after.map(entry => [identity(entry), entry])) : new Map(Object.entries(after));
    const parts = [];
    let last = start + 1;
    let gap = '';
    let separator;
    let colon = ':';
    let i = 0;
    for (const [key, span] of members) {
      const space = text.slice(last, span.start);
      if (i === 0) gap = space;
      if (i === 1) separator = space;
      const prefix = text.slice(span.start, span.body);
      if (!array) colon = prefix.slice(prefix.lastIndexOf('"') + 1);
      const name = array ? identity(before[key]) : key;
      if (pending.has(name)) {
        const body = render(before[key], pending.get(name), span.body, span.end);
        parts.push((parts.length ? space : gap) + prefix + body);
        pending.delete(name);
      }
      last = span.end;
      i++;
    }
    const tail = text.slice(last, end);
    const newline = /\r?\n/.exec(tail)?.[0];
    if (!members.size && newline) {
      const indent = tail.slice(tail.lastIndexOf('\n') + 1, -1);
      gap = newline + indent + (indent.includes('\t') ? '\t' : '  ');
    }
    for (const [key, item] of pending) {
      const space = parts.length ? (separator ?? ',' + (gap || ' ')) : gap;
      parts.push(space + (array ? '' : JSON.stringify(key) + colon) + JSON.stringify(item));
    }
    return text[start] + parts.join('') + tail;
  }

  function rewrite(next) {
    const { start, end } = ranges.get(value);
    const output = text.slice(0, start) + render(value, next, start, end) + text.slice(end);
    if (!isDeepStrictEqual(JSON.parse(output), next)) throw new Error('inconsistent copy');
    return output;
  }
  return { value, rewrite };
}
