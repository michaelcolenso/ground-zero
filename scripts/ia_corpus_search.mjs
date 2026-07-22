#!/usr/bin/env node
// Phase 0 — corpus discovery.
//
// Runs the tiered query set from ground-zero-corpus-dataset.md against the
// Internet Archive advancedsearch API, paginates through every hit, and
// appends candidates to data/corpus/candidates.jsonl with tier + query
// provenance. Idempotent: reruns dedupe on (identifier) keeping all tiers
// and queries an identifier was discovered by.
//
// Usage:
//   node scripts/ia_corpus_search.mjs            # all tiers
//   node scripts/ia_corpus_search.mjs --tier T1  # one tier only

import { writeFile, mkdir } from 'node:fs/promises';
import { existsSync } from 'node:fs';
import { readFile } from 'node:fs/promises';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..');
const OUT = join(ROOT, 'data/corpus/candidates.jsonl');
const API = 'https://archive.org/advancedsearch.php';
const FIELDS = ['identifier', 'title', 'creator', 'collection', 'date', 'year', 'downloads', 'licenseurl', 'mediatype'];

// tier → queries. T3 hits are noisy by design and get needs_triage: true.
const TIERS = {
  T1: ['identifier:gov.doe.08*'],
  T2: [
    'collection:llnlnucleartests',
    'creator:"Lawrence Livermore National Laboratory"',
    'title:"Declassified U.S. Nuclear Test Film"',
  ],
  T3: [
    'mediatype:movies AND (title:(nuclear test) OR subject:"nuclear weapons testing" OR subject:"atomic bomb") AND year:[1945 TO 1963]',
    'collection:FedFlix AND (nuclear OR atomic)',
    'identifier:111-LC-*',
    'collection:PeriscopeFilm AND (atomic OR nuclear)',
  ],
};

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function search(query, tier) {
  const hits = [];
  let page = 1;
  for (;;) {
    const url = `${API}?q=${encodeURIComponent(query)}&fl[]=${FIELDS.join('&fl[]=')}&rows=200&page=${page}&output=json`;
    let res;
    for (let attempt = 0; attempt < 4; attempt++) {
      try {
        res = await fetch(url);
        if (res.status === 429 || res.status >= 500) throw new Error(`HTTP ${res.status}`);
        break;
      } catch (e) {
        if (attempt === 3) throw e;
        await sleep(1000 * 2 ** attempt);
      }
    }
    const json = await res.json();
    const docs = json?.response?.docs || [];
    for (const d of docs) {
      hits.push({
        identifier: d.identifier,
        title: d.title ?? null,
        creator: d.creator ?? null,
        collection: d.collection ?? [],
        date: d.date ?? null,
        year: d.year ?? null,
        downloads: d.downloads ?? 0,
        licenseurl: d.licenseurl ?? null,
        mediatype: d.mediatype ?? null,
        tier,
        query,
        needs_triage: tier === 'T3',
      });
    }
    const total = json?.response?.numFound ?? 0;
    if (page * 200 >= total || docs.length === 0) return { hits, total };
    page++;
    await sleep(500); // stay well under IA rate limits
  }
}

async function main() {
  const onlyTier = process.argv.includes('--tier')
    ? process.argv[process.argv.indexOf('--tier') + 1]
    : null;

  const byId = new Map();
  // Preserve existing rows on rerun (merge provenance).
  if (existsSync(OUT)) {
    for (const line of (await readFile(OUT, 'utf8')).split('\n')) {
      if (!line.trim()) continue;
      const row = JSON.parse(line);
      byId.set(row.identifier, { ...row, tier: [row.tier].flat(), query: [row.query].flat() });
    }
  }

  for (const [tier, queries] of Object.entries(TIERS)) {
    if (onlyTier && tier !== onlyTier) continue;
    for (const q of queries) {
      process.stderr.write(`· ${tier}  ${q}\n`);
      const { hits, total } = await search(q, tier);
      process.stderr.write(`  ${hits.length}/${total} hit(s)\n`);
      for (const h of hits) {
        const prev = byId.get(h.identifier);
        if (prev) {
          if (!prev.tier.includes(tier)) prev.tier.push(tier);
          if (!prev.query.includes(q)) prev.query.push(q);
          prev.needs_triage = prev.needs_triage && h.needs_triage;
        } else {
          byId.set(h.identifier, { ...h, tier: [tier], query: [q] });
        }
      }
      await sleep(500);
    }
  }

  await mkdir(dirname(OUT), { recursive: true });
  const rows = [...byId.values()].sort((a, b) => a.identifier.localeCompare(b.identifier));
  await writeFile(OUT, rows.map((r) => JSON.stringify(r)).join('\n') + '\n');

  const movies = rows.filter((r) => r.mediatype === 'movies');
  const counts = {};
  for (const r of movies) for (const t of r.tier) counts[t] = (counts[t] || 0) + 1;
  console.log(`\n${movies.length} unique movie item(s) → ${OUT.replace(ROOT + '/', '')}`);
  console.log('by tier:', JSON.stringify(counts));
}

main().catch((e) => { console.error(e); process.exit(1); });
