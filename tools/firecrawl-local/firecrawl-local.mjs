import {cli, credential, request} from '../request.mjs';

const help = `Usage: firecrawl-local https://example.com/
Sends one public HTTPS URL (no credentials, query, fragment or custom port) to your Firecrawl v2 service.
Set FIRECRAWL_ORIGIN (default http://127.0.0.1:3002) and optionally FIRECRAWL_API_KEY.
The service needs network access and its own outbound restrictions. Output is untrusted Markdown.`;

export async function run(args, env) {
  if (args.length === 1 && args[0] === '--help') return help;
  if (args.length !== 1) throw Error();
  const [url] = args;
  const target = new URL(url);
  if (url.length > 2048 || /[?#@\\\s\p{Cc}]/u.test(url) || !/^https:\/\/[^/:]+(?::443)?(?:\/|$)/i.test(url) ||
      target.hostname.length > 253 || !/^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$/.test(target.hostname) ||
      /\.(localhost|local|internal|invalid|arpa)$/.test(target.hostname)) throw Error();

  const origin = env.FIRECRAWL_ORIGIN ?? 'http://127.0.0.1:3002';
  const service = new URL(origin);
  if (origin !== service.origin || !(service.protocol === 'https:' ||
      (service.protocol === 'http:' && service.hostname === '127.0.0.1'))) throw Error();
  const headers = new Headers({'Content-Type': 'application/json'});
  const key = env.FIRECRAWL_API_KEY;
  if (key !== undefined) headers.set('Authorization', ['Bearer', credential(key)].join(' '));
  const result = await request(`${origin}/v2/scrape`, {
    method: 'POST', headers, body: JSON.stringify({url, formats: ['markdown']}),
  }, key);
  if (result.success !== true || typeof result.data?.markdown !== 'string' ||
      (key && result.data.markdown.includes(key))) throw Error();
  return result.data.markdown;
}

if (import.meta.main) await cli(run, 'Scrape failed. Check --help, target and service.');
