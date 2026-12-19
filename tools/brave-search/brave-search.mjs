import {parseArgs} from 'node:util';
import {cli, credential, request} from '../request.mjs';

const help = `Usage: brave-search [--count 1..20] [--lang en] [--country US] [--freshness pd|pw|pm|py] [--json] QUERY...
Sends your query to Brave Search. Requires BRAVE_SEARCH_API_KEY. No local cache.
Use --check to check the variable offline.`;

export async function run(args, env) {
  if (args.length === 1 && args[0] === '--help') return help;
  const key = credential(env.BRAVE_SEARCH_API_KEY);
  if (args.length === 1 && args[0] === '--check') return 'Key present (not authenticated)';
  const {values, positionals} = parseArgs({args, allowPositionals: true, options: {
    count: {type: 'string', short: 'n', default: '5'}, lang: {type: 'string'}, country: {type: 'string'},
    freshness: {type: 'string'}, json: {type: 'boolean'},
  }});
  const query = positionals.join(' ').trim();
  const {count, lang, country, freshness} = values;
  if (!query || query.length > 400 || query.includes(key) || !/^(?:[1-9]|1\d|20)$/.test(count) ||
      (lang != null && !/^[a-z]{2}(?:-[a-z]{2})?$/i.test(lang)) ||
      (country != null && !/^[a-z]{2}$/i.test(country)) ||
      (freshness != null && !/^p[dwmy]$/.test(freshness))) throw Error();
  const params = new URLSearchParams({q: query, count, text_decorations: 'false'});
  if (lang) params.set('search_lang', lang);
  if (country) params.set('country', country);
  if (freshness) params.set('freshness', freshness);
  const url = `https://api.search.brave.com/res/v1/web/search?${params}`;
  const headers = new Headers({Accept: 'application/json'});
  headers.set('X-Subscription-Token', key);
  const data = await request(url, {headers}, key);
  const results = (data.web?.results ?? []).slice(0, Number(count)).map(({title, url, description = ''}) => {
    if (![title, url, description].every(s => typeof s === 'string') || !/^https?:\/\//i.test(url)) throw Error();
    return {title, url, description};
  });
  if (values.json) return JSON.stringify({query, results});
  return results.map(r => [r.title, r.url, r.description].map(s => s.replace(/\p{Cc}/gu, ' ')).join('\n')).join('\n\n');
}

if (import.meta.main) await cli(run, 'Search failed. Check --help, access and subscription.');
