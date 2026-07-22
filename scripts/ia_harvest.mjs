#!/usr/bin/env node
// Phase 0 — metadata harvest, license triage, dedupe + shot parsing.
//
// For each candidate in data/corpus/candidates.jsonl: fetch
// https://archive.org/metadata/<id> at ≤2 req/s (cache-first into
// .cache/ia_meta/<id>.json, resumable), normalize into
// data/corpus/films_harvested.jsonl using the films.json schema plus corpus
// fields, assign a license_bucket, and parse LLNL shot titles into
// data/corpus/shot_map.json.
//
// Usage:
//   node scripts/ia_harvest.mjs                 # full harvest (network)
//   node scripts/ia_harvest.mjs --cached-only   # normalize only what's cached
//   node scripts/ia_harvest.mjs --id <ia_id>    # one item

import { readFile, writeFile, mkdir } from 'node:fs/promises';
import { existsSync } from 'node:fs';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..');
const CANDIDATES = join(ROOT, 'data/corpus/candidates.jsonl');
const OUT = join(ROOT, 'data/corpus/films_harvested.jsonl');
const SHOT_MAP = join(ROOT, 'data/corpus/shot_map.json');
const META_CACHE = join(ROOT, '.cache/ia_meta');
const RATE_MS = 500; // ≤2 req/s

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

// ---- license triage -------------------------------------------------------
// Buckets (docs/corpus-licensing.md):
//   us-gov-pd        (a) US Government work — public domain
//   license-ok       (b) explicit PD/CC0/CC-BY-compatible licenseurl
//   mirror-of-us-gov (c) third-party mirror of (a); rights unchanged
//   review-exclude   (d) commercial licensor, asserted non-PD terms, or unclear
const GOV_CREATOR = /\b(department of energy|department of defense|atomic energy commission|lawrence livermore|lookout mountain|u\.?s\.?\s+(army|navy|air force|government|department)|united states\.|federal civil defense|joint task force)/i;
const PD_LICENSE = /publicdomain\/(zero|mark)|licenses\/publicdomain|licenses\/by\//i;

// (c-helper) Mirrors carrying LLNL's 2017 release naming verbatim
// ("Declassified U.S. Nuclear Test Film #NN") — see docs/corpus-licensing.md.
const LLNL_TITLE_RE = /^Declassified U\.S\. Nuclear Test Film #\d+/i;
function isLlnlTitleMirror(candidate, meta) {
  return LLNL_TITLE_RE.test(String(meta?.title ?? candidate.title ?? ''))
    && candidate.identifier.startsWith('youtube-');
}

function licenseBucket(candidate, meta) {
  const id = candidate.identifier;
  const colls = (meta?.collection ?? candidate.collection ?? []).map((c) => String(c).toLowerCase());
  const creator = String(meta?.creator ?? candidate.creator ?? '');
  const lic = meta?.licenseurl ?? candidate.licenseurl ?? '';

  // (d) commercial stock / asserted non-PD terms — never advances past Phase 1.
  if (colls.some((c) => c.includes('periscopefilm') || c.includes('stockfootage') || c.includes('35mmstock')))
    return 'review-exclude';
  if (lic && !PD_LICENSE.test(lic)) return 'review-exclude';

  // (c) LLNL-title mirrors (provenance inferred from title convention).
  if (isLlnlTitleMirror(candidate, meta)) return 'mirror-of-us-gov';

  // (a) US Gov work.
  if (/^gov\.doe\./.test(id) || GOV_CREATOR.test(creator)) {
    // third-party mirror of a gov work (youtube-*, folkscanomy) is bucket (c).
    if (colls.includes('llnlnucleartests') || id.startsWith('youtube-') || colls.includes('mirrortube'))
      return 'mirror-of-us-gov';
    return 'us-gov-pd';
  }
  // (b) explicit compatible license.
  if (lic && PD_LICENSE.test(lic)) return 'license-ok';
  // (d) unclear provenance.
  return 'review-exclude';
}

// ---- derivative pick (same policy as scripts/ingest-detonations.mjs) ------
function pickDerivative(files = []) {
  const vids = files.filter((f) => /\.(mp4|m4v|ogv|webm)$/i.test(f.name || ''));
  const mp4 = vids
    .filter((f) => /\.mp4$/i.test(f.name))
    .sort((a, b) => (+a.size || Infinity) - (+b.size || Infinity))[0];
  const chosen = mp4 || vids.sort((a, b) => (+a.size || Infinity) - (+b.size || Infinity))[0];
  if (!chosen) return null;
  return { name: chosen.name, size: +chosen.size || null, md5: chosen.md5 || null, length_s: parseDuration(chosen.length) };
}

function parseDuration(len) {
  if (len == null) return null;
  if (typeof len === 'number') return len;
  if (/^\d+(\.\d+)?$/.test(len)) return parseFloat(len);
  const p = String(len).split(':').map(Number);
  return p.reduce((a, v) => a * 60 + v, 0);
}

// ---- LLNL shot parsing: "Operation <X> - <Shot> <roll#>" ------------------
const SHOT_RE = /^Operation\s+([A-Za-z0-9-]+)\s+-\s+([A-Za-z][A-Za-z' ]*?)\s+(\d{5,6})(?:\s+(GMX.*|HiRez))?$/i;
function parseShot(title = '') {
  const m = title.match(SHOT_RE);
  if (!m) return null;
  const norm = (s) => s.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '');
  return {
    operation: m[1].replace(/dominick/i, 'Dominic').replace(/hardtack-1/i, 'Hardtack I').replace(/hardtack-2/i, 'Hardtack II'),
    shot: m[2].trim(),
    roll: m[3],
    variant: m[4] || null,
    dedupe_key: `${norm(m[1].replace('Dominick', 'Dominic'))}/${norm(m[2])}/${m[3]}`,
  };
}

// ---- metadata fetch (cache-first, ≤2 req/s, backoff) ----------------------
async function fetchMeta(id, { cachedOnly }) {
  const cachePath = join(META_CACHE, `${id}.json`);
  if (existsSync(cachePath)) return JSON.parse(await readFile(cachePath, 'utf8'));
  if (cachedOnly) return null;
  let lastErr;
  for (let attempt = 0; attempt < 4; attempt++) {
    try {
      const res = await fetch(`https://archive.org/metadata/${id}`);
      if (res.status === 404) return { _missing: true };
      if (res.status === 429 || res.status >= 500) throw new Error(`HTTP ${res.status}`);
      const json = await res.json();
      await mkdir(META_CACHE, { recursive: true });
      await writeFile(cachePath, JSON.stringify(json));
      await sleep(RATE_MS);
      return json;
    } catch (e) {
      lastErr = e;
      await sleep(RATE_MS * 2 ** attempt);
    }
  }
  throw lastErr;
}

function slugify(s) {
  return String(s).toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '').slice(0, 60);
}

async function main() {
  const args = process.argv.slice(2);
  const cachedOnly = args.includes('--cached-only');
  const onlyId = args.includes('--id') ? args[args.indexOf('--id') + 1] : null;

  const candidates = (await readFile(CANDIDATES, 'utf8'))
    .split('\n').filter(Boolean).map(JSON.parse)
    .filter((c) => c.mediatype === 'movies')
    .filter((c) => !onlyId || c.identifier === onlyId);

  const harvested = [];
  const shotMap = {};
  const seen = new Map(); // identifier → row (exact dupe removal)
  const skipped = [];
  let fetched = 0;

  for (const c of candidates) {
    let meta;
    try {
      meta = await fetchMeta(c.identifier, { cachedOnly });
    } catch (e) {
      skipped.push([c.identifier, `fetch: ${e.message}`]);
      continue;
    }
    if (!meta) { skipped.push([c.identifier, 'not cached (run without --cached-only)']); continue; }
    if (meta._missing || !meta.metadata) { skipped.push([c.identifier, 'missing on IA']); continue; }
    fetched++;

    const m = meta.metadata;
    const deriv = pickDerivative(meta.files);
    const shot = parseShot(m.title || c.title || '');
    const bucket = licenseBucket(c, meta);
    const primaryTier = c.tier.includes('T1') ? 'T1' : c.tier.includes('T2') ? 'T2' : 'T3';
    let slug = shot
      ? `${slugify(shot.operation)}-${slugify(shot.shot)}-${shot.roll}${shot.variant ? '-' + slugify(shot.variant) : ''}`
      : slugify((m.title || c.identifier).replace(/^Nuclear Test Film - /, ''));
    // Two mirrors of the same roll share a slug — keep both, disambiguated.
    if (seen.has(c.identifier)) continue; // exact dupe
    if ([...seen.values()].some((r) => r.id === slug)) {
      slug = `${slug}-${Buffer.from(c.identifier).toString('base64url').slice(0, 6).toLowerCase()}`;
    }

    const row = {
      id: slug,
      operation_id: null, // cross-referenced into shot_map; owner maps to data/operations.json
      title: m.title ?? c.title,
      ia_identifier: c.identifier,
      ia_url: `https://archive.org/details/${c.identifier}`,
      downloads: c.downloads ?? 0,
      creator: m.creator ?? c.creator ?? null,
      yield_kt: null,
      test_name: shot ? `${shot.operation} ${shot.shot}` : null,
      test_date: null, // enriched from DOE/NV-209 where known (shot_map.json)
      location: null,
      // corpus fields
      collections: m.collection ?? c.collection ?? [],
      licenseurl: m.licenseurl ?? c.licenseurl ?? null,
      runtime_s: deriv?.length_s ?? null,
      derivative: deriv ? { name: deriv.name, size: deriv.size, md5: deriv.md5 } : null,
      mediatype: m.mediatype ?? c.mediatype,
      publicdate: m.publicdate ?? null,
      uploader: m.uploader ?? null,
      tier: primaryTier,
      tiers_seen: c.tier,
      license_bucket: bucket,
      // title-rule mirrors keep needs_triage until titles are cross-checked
      // against the LLNL originals (docs/corpus-licensing.md appendix).
      needs_triage: (c.needs_triage ?? false) || isLlnlTitleMirror(c, meta),
      dedupe_key: shot ? shot.dedupe_key : `item/${c.identifier}`,
    };
    if (!deriv) { skipped.push([c.identifier, 'no video derivative']); continue; }
    if (seen.has(c.identifier)) continue; // exact dupe
    seen.set(c.identifier, row);
    harvested.push(row);
    if (shot) shotMap[c.identifier] = shot;
  }

  await mkdir(dirname(OUT), { recursive: true });
  harvested.sort((a, b) => a.ia_identifier.localeCompare(b.ia_identifier));
  await writeFile(OUT, harvested.map((r) => JSON.stringify(r)).join('\n') + '\n');
  await writeFile(SHOT_MAP, JSON.stringify(shotMap, null, 2) + '\n');

  // ---- dedupe report ----
  const buckets = {};
  for (const r of harvested) buckets[r.license_bucket] = (buckets[r.license_bucket] || 0) + 1;
  const shotGroups = new Map();
  for (const r of harvested) {
    if (!r.dedupe_key.startsWith('item/')) shotGroups.set(r.dedupe_key, (shotGroups.get(r.dedupe_key) || 0) + 1);
  }
  const multiCam = [...shotGroups.entries()].filter(([, n]) => n > 1);
  console.log(`\nharvested ${harvested.length} film(s) from ${fetched} metadata record(s)`);
  console.log(`license buckets: ${JSON.stringify(buckets)}`);
  console.log(`unique shots: ${shotGroups.size} (${multiCam.length} multi-camera: ${multiCam.map(([k, n]) => `${k}×${n}`).join(', ') || 'none'})`);
  const excluded = harvested.filter((r) => r.license_bucket === 'review-exclude');
  console.log(`review-exclude: ${excluded.length} — ${excluded.map((r) => r.ia_identifier).join(', ') || 'none'}`);
  const periscopeBad = harvested.filter((r) =>
    r.collections.some((c) => String(c).toLowerCase().includes('periscopefilm')) && r.license_bucket !== 'review-exclude');
  if (periscopeBad.length) {
    console.error(`✘ ${periscopeBad.length} PeriscopeFilm row(s) without review-exclude!`);
    process.exitCode = 1;
  }
  if (skipped.length) console.log(`skipped ${skipped.length}: ${skipped.map(([i, w]) => `${i} (${w})`).join('; ')}`);
}

main().catch((e) => { console.error(e); process.exit(1); });
