'use strict';

function parseOrigin(line) {
  const text = line.replace(/\n$/, '');
  const url = new URL(text);
  if (url.protocol !== 'https:' || text !== url.origin) throw Error();
  return url.origin;
}

function healthy(body) {
  try {
    const value = JSON.parse(body);
    return value?.status === 'ok' && Object.keys(value).length === 1 && !body.includes(',');
  } catch { return false; }
}

module.exports = { directory: 'https-observer', parseOrigin, healthy };
