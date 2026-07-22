#!/usr/bin/env node
// Phase 1 — shared IA derivative downloader.
//
// Picks the smallest IA video derivative (mp4|m4v|ogv|webm) for an item —
// metadata cache-first via .cache/ia_meta/<id>.json — and curls it into
// .cache/detonations/<key>/. Writes/updates the per-film state.json with the
// chosen derivative {name,size,md5} so the batch runner and the provenance
// block can cite exactly what was analyzed.
//
// Used by scripts/detect_batch.py; also callable standalone:
//   node scripts/ia_download.mjs <key> <ia_identifier>
// Exit codes: 0 ok (or already present) · 1 no derivative / download failed.

import { execFile } from 'node:child_process';
import { promisify } from 'node:util';
import { readFile, writeFile, mkdir, stat, rename } from 'node:fs/promises';
import { existsSync } from 'node:fs';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';

const exec = promisify(execFile);
const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..');
const CACHE = join(ROOT, '.cache/detonations');
const META_CACHE = join(ROOT, '.cache/ia_meta');

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function loadMeta(iaId) {
  const cachePath = join(META_CACHE, `${iaId}.json`);
  if (existsSync(cachePath)) return JSON.parse(await readFile(cachePath, 'utf8'));
  let lastErr;
  for (let attempt = 0; attempt < 4; attempt++) {
    try {
      const res = await fetch(`https://archive.org/metadata/${iaId}`);
      if (res.status === 429 || res.status >= 500) throw new Error(`HTTP ${res.status}`);
      const json = await res.json();
      await mkdir(META_CACHE, { recursive: true });
      await writeFile(cachePath, JSON.stringify(json));
      await sleep(500); // ≤2 req/s
      return json;
    } catch (e) { lastErr = e; await sleep(500 * 2 ** attempt); }
  }
  throw lastErr;
}

function pickDerivative(files = []) {
  const vids = files.filter((f) => /\.(mp4|m4v|ogv|webm)$/i.test(f.name || ''));
  const mp4 = vids.filter((f) => /\.mp4$/i.test(f.name))
    .sort((a, b) => (+a.size || Infinity) - (+b.size || Infinity))[0];
  return mp4 || vids.sort((a, b) => (+a.size || Infinity) - (+b.size || Infinity))[0] || null;
}

async function writeState(dir, patch) {
  const p = join(dir, 'state.json');
  const cur = existsSync(p) ? JSON.parse(await readFile(p, 'utf8')) : {};
  const next = { ...cur, ...patch };
  const tmp = `${p}.tmp`;
  await writeFile(tmp, JSON.stringify(next, null, 2));
  await rename(tmp, p); // atomic: kill -9 mid-run never leaves a torn state
  return next;
}

async function main() {
  const [key, iaId] = process.argv.slice(2);
  if (!key || !iaId) { console.error('usage: ia_download.mjs <key> <ia_identifier>'); process.exit(1); }
  const dir = join(CACHE, key);
  await mkdir(dir, { recursive: true });

  const meta = await loadMeta(iaId);
  const chosen = pickDerivative(meta.files);
  if (!chosen) { console.error(`no video derivative for ${iaId}`); process.exit(1); }

  const dest = join(dir, chosen.name);
  if (existsSync(dest) && (await stat(dest)).size > 0) {
    console.log(`✓ cached ${chosen.name}`);
  } else {
    const url = `https://archive.org/download/${iaId}/${encodeURIComponent(chosen.name)}`;
    console.log(`↓ ${url} (${chosen.size ? (+chosen.size / 1e6).toFixed(1) + ' MB' : 'size unknown'})`);
    await exec('curl', ['-sL', '--fail', '--retry', '3', '--retry-delay', '5', '-o', `${dest}.part`, url],
      { maxBuffer: 1 << 26 });
    await rename(`${dest}.part`, dest);
  }
  const st = await stat(dest);
  const derivative = { name: chosen.name, size: +chosen.size || st.size, md5: chosen.md5 || null };
  await writeState(dir, { stage: 'downloaded', ia_identifier: iaId, derivative, downloaded_at: new Date().toISOString() });
  console.log(`✓ ${key}: ${chosen.name} → state downloaded`);
}

main().catch((e) => { console.error(e.message || e); process.exit(1); });
