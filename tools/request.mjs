// One bounded response. Never forward a credential across redirects, log
// request diagnostics, or print a credential echoed by an upstream service.
export async function request(url, options, key, timeout = 25000) {
  const response = await fetch(url, {...options, redirect: 'error', signal: AbortSignal.timeout(timeout)});
  if (!response.ok || !/^application\/json(?:;|$)/i.test(response.headers.get('content-type'))) {
    await response.body?.cancel();
    throw Error();
  }
  let size = 0;
  const chunks = [];
  for await (const chunk of response.body) {
    size += chunk.length;
    if (size > 2 * 1024 * 1024) throw Error();
    chunks.push(chunk);
  }
  const data = JSON.parse(new TextDecoder('utf-8', {fatal: true}).decode(Buffer.concat(chunks)));
  if (key && JSON.stringify(data).includes(key)) throw Error();
  return data;
}

export function credential(value) {
  if (typeof value !== 'string' || !/^[!-~]{1,512}$/.test(value)) throw Error();
  return value;
}

export async function cli(run, hint) {
  try {
    console.log(await run(process.argv.slice(2), process.env));
  } catch {
    console.error(hint);
    process.exitCode = 1;
  }
}
