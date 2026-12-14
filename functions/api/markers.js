import { markers, films, json } from '../_lib/dataset.js';

// GET /api/markers — the reviewed marker file, plus per-film chapters.
//   ?film=<slug> narrows to one film.
export function onRequestGet({ request }) {
  const slug = new URL(request.url).searchParams.get('film');
  const pick = (f) => ({
    film: f.slug,
    ia_identifier: f.ia_identifier,
    status: f.marker_status,
    chapters: f.chapters,
    markers: f.markers,
  });
  if (slug) {
    const f = films.find((x) => x.slug === slug);
    return f ? json(pick(f)) : json({ error: 'not_found', slug }, { maxAge: 60 });
  }
  return json({ schema: markers?.schema ?? null, films: films.filter((f) => f.marker_count > 0).map(pick) });
}
