// Single source of truth for derived data. Imported by BOTH the static-site
// build (scripts/build.mjs, running under Node) and the Cloudflare Pages API
// functions (functions/api/*, bundled by wrangler). Pure functions only —
// no filesystem, no platform APIs — so it runs identically in both worlds.

import { FILM_CONTENT, OPERATION_LEGACY } from './content.mjs';

// Hiroshima (Little Boy) ~= 15 kt. The unit that makes megatons legible.
export const HIROSHIMA_KT = 15;

// The last U.S. atmospheric nuclear test: shot Tightrope, Operation Dominic,
// over Johnston Island. After this, all U.S. testing went underground.
export const LAST_ATMOSPHERIC_TEST = '1962-11-04';

export function slugify(s) {
  return String(s)
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '');
}

// Yield bands drive the color coding (green / amber / red) across the whole site.
export function yieldCategory(kt) {
  if (kt == null) return 'unknown';
  if (kt < 50) return 'low';
  if (kt < 1000) return 'med';
  return 'high';
}

export function hiroshimas(kt) {
  if (kt == null) return null;
  return kt / HIROSHIMA_KT;
}

// "10.4 Mt" / "225 kt" — human-readable yield.
export function formatYield(kt) {
  if (kt == null) return 'Unknown yield';
  if (kt >= 1000) {
    const mt = kt / 1000;
    return `${Number.isInteger(mt) ? mt : mt.toFixed(1)} Mt`;
  }
  return `${kt} kt`;
}

function iaThumb(id) {
  return `https://archive.org/services/img/${id}`;
}
function iaEmbed(id) {
  return `https://archive.org/embed/${id}`;
}

// ---- Markers (data/markers.json) ------------------------------------------
// Hand-reviewed moments per film. Optional everywhere: the site builds the same
// without the file, just without chapters.

const pad2 = (n) => String(n).padStart(2, '0');

// "H:MM:SS" for long films, "M:SS" under an hour.
export function timecode(sec) {
  const s = Math.max(0, Math.round(sec));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const r = s % 60;
  return h ? `${h}:${pad2(m)}:${pad2(r)}` : `${m}:${pad2(r)}`;
}

// IA's embed honours ?start=; land two seconds early so the viewer gets a beat.
export function embedAt(iaIdentifier, t) {
  return `https://archive.org/embed/${iaIdentifier}?start=${Math.max(0, Math.round(t) - 2)}`;
}

const CHAPTER_GAP_S = 90;

// Group markers into chapters: each first-take detonation starts one, and so
// does any marker that follows a long gap (or opens the film). Everything else
// (cloud, shock wave, effects, replays, other angles) hangs off the chapter it
// follows as "more moments", so a long shot reads as one entry, not six.
export function buildChapters(markers) {
  const chapters = [];
  let cur = null;
  for (const m of markers) {
    const startsChapter =
      !cur ||
      (m.take === 'first' && m.kind === 'detonation') ||
      m.t - cur.last_t > CHAPTER_GAP_S;
    if (startsChapter) {
      cur = { ...m, last_t: m.t, items: [] };
      chapters.push(cur);
    } else {
      cur.items.push(m);
      cur.last_t = m.t;
    }
  }
  return chapters.map(({ last_t, ...c }, i) => ({
    ...c,
    end_t: chapters[i + 1] ? chapters[i + 1].t : null,
  }));
}

function filmMarkers(markers, film) {
  const rec = markers?.films?.[film.id];
  const list = (rec?.markers || [])
    .slice()
    .sort((a, b) => a.t - b.t)
    .map((m) => ({ ...m, timecode: timecode(m.t), embed_at: embedAt(film.ia_identifier, m.t) }));
  const blast = list.find((m) => m.kind === 'detonation' && m.take === 'first') || null;
  return {
    markers: list,
    marker_count: list.length,
    marker_status: rec?.status || null, // reviewed | needs_human | null
    chapters: buildChapters(list),
    blast_t: blast ? blast.t : null,
    blast_at: blast ? blast.embed_at : null,
  };
}

export function enrichFilms(rawFilms, rawOperations, markers = null) {
  const opById = new Map(rawOperations.map((o) => [o.id, o]));
  return rawFilms.map((f) => {
    const content = FILM_CONTENT[f.id] || {};
    const op = f.operation_id ? opById.get(f.operation_id) : null;
    return {
      ...f,
      slug: f.id,
      operation_name: op ? op.name : null,
      operation_slug: op ? op.id : null,
      yield_category: yieldCategory(f.yield_kt),
      hiroshima_equiv: f.yield_kt != null ? Math.round(hiroshimas(f.yield_kt)) : null,
      yield_label: formatYield(f.yield_kt),
      thumbnail_url: iaThumb(f.ia_identifier),
      embed_url: iaEmbed(f.ia_identifier),
      description: content.description || null,
      aftermath: content.aftermath || null,
      weapon: content.weapon || null,
      ...filmMarkers(markers, f),
    };
  });
}

export function enrichOperations(rawOperations, rawFilms, markers = null) {
  return rawOperations
    .map((o) => {
      const films = rawFilms.filter((f) => f.operation_id === o.id);
      const counts = films.map((f) => markers?.films?.[f.id]?.markers?.length || 0);
      return {
        ...o,
        slug: o.id,
        film_count: films.length,
        film_ids: films.map((f) => f.id),
        yield_category: yieldCategory(o.max_yield_kt),
        hiroshima_equiv: o.max_yield_kt != null ? Math.round(hiroshimas(o.max_yield_kt)) : null,
        yield_label: formatYield(o.max_yield_kt),
        legacy: OPERATION_LEGACY[o.id] || null,
        marked_films: counts.filter((n) => n > 0).length,
        marker_count: counts.reduce((a, b) => a + b, 0),
      };
    })
    .sort((a, b) => a.year - b.year);
}

export function computeStats(operations, films) {
  const datedFilms = films.filter((f) => f.test_date && /^\d{4}/.test(f.test_date));
  const years = operations.map((o) => o.year);
  const biggest = operations.reduce(
    (m, o) => (o.max_yield_kt > (m?.max_yield_kt ?? -1) ? o : m),
    null
  );
  return {
    operation_count: operations.length,
    film_count: films.length,
    test_count: operations.reduce((s, o) => s + (o.total_tests || 0), 0),
    year_min: Math.min(...years),
    year_max: Math.max(...years),
    largest_test: biggest
      ? {
          name: biggest.name,
          slug: biggest.slug,
          yield_kt: biggest.max_yield_kt,
          yield_label: formatYield(biggest.max_yield_kt),
          hiroshima_equiv: Math.round(hiroshimas(biggest.max_yield_kt)),
        }
      : null,
    last_atmospheric_test: LAST_ATMOSPHERIC_TEST,
    total_documented_views: films.reduce((s, f) => s + (f.downloads || 0), 0),
    marker_count: films.reduce((s, f) => s + (f.marker_count || 0), 0),
    marked_films: films.filter((f) => f.marker_count > 0).length,
    generated_at: new Date().toISOString(),
  };
}
