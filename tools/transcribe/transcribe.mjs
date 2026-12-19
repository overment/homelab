import {spawnSync} from 'node:child_process';
import {closeSync, constants, fstatSync, openSync, readFileSync} from 'node:fs';
import {parseArgs} from 'node:util';
import {buildExtra, composePrompt} from './prompt.js';
import {cli, credential, request} from '../request.mjs';

const help = `Usage: transcribe [--model NAME] [--lang LANGUAGE] [--timestamps] [--verbatim] FILE
Sends the first audio stream to Google Gemini using GEMINI_API_KEY. Charges may apply.
Use approved local media only. Maximum 12 MiB after FLAC conversion. Transcript on stdout.`;

function audio(path) {
  const fd = openSync(path, constants.O_RDONLY | constants.O_NOFOLLOW | constants.O_NONBLOCK);
  try {
    if (!fstatSync(fd).isFile()) throw Error();
    // Seekable stdin, no playlist, network, attached pictures or source metadata.
    const result = spawnSync('ffmpeg', [
      '-nostdin', '-v', 'error', '-xerror', '-err_detect', 'explode', '-protocol_whitelist', 'fd',
      '-format_whitelist', 'wav,mp3,flac,ogg,aac,mov,mp4,m4a,3gp,3g2,mj2,matroska,webm,mpeg,mpegts',
      '-i', 'fd:', '-map', '0:a:0', '-map_metadata', '-1', '-map_metadata:s:a', '-1', '-map_chapters', '-1',
      '-ac', '1', '-ar', '16000', '-f', 'flac', 'pipe:1',
    ], {env: {PATH: process.env.PATH}, stdio: [fd, 'pipe', 'pipe'], maxBuffer: 12 * 1024 * 1024, timeout: 120000});
    if (result.error || result.status !== 0 || result.stderr.length || !result.stdout.length) throw Error();
    return result.stdout.toString('base64');
  } finally {
    closeSync(fd);
  }
}

export async function run(args, env) {
  if (args.length === 1 && args[0] === '--help') return help;
  if (args.length === 1 && args[0] === '--version') return '1.0.0';
  const {values, positionals} = parseArgs({args, allowPositionals: true, options: {
    model: {type: 'string', default: 'gemini-3.7-flash'}, lang: {type: 'string'},
    timestamps: {type: 'boolean'}, verbatim: {type: 'boolean'},
  }});
  if (positionals.length !== 1 || !/^gemini-[a-z0-9._-]+$/.test(values.model)) throw Error();
  const key = credential(env.GEMINI_API_KEY);
  const core = readFileSync(new URL('./core.md', import.meta.url), 'utf8');
  const url = `https://generativelanguage.googleapis.com/v1beta/models/${values.model}:generateContent`;
  const headers = new Headers({'Content-Type': 'application/json'});
  headers.set('x-goog-api-key', key);
  const data = await request(url, {
    method: 'POST', headers,
    body: JSON.stringify({
      systemInstruction: {parts: [{text: composePrompt(core, buildExtra(values))}]},
      contents: [{role: 'user', parts: [{inlineData: {mimeType: 'audio/flac', data: audio(positionals[0])}}]}],
    }),
  }, key, 180000);
  const [candidate] = data.candidates;
  if (candidate.finishReason !== 'STOP') throw Error();
  const text = candidate.content.parts.filter(p => !p.thought).map(p => p.text).join('').trim();
  if (!text || text.includes(key)) throw Error();
  return text;
}

if (import.meta.main) await cli(run, 'No complete transcript. Check --help, key, FFmpeg, input size and model.');
