/* Film page: chapter links already work without JavaScript (target="player"
   navigates the named iframe). This adds an active state, brings the player
   back into view on small screens, and honours /films/<slug>/#t<seconds>. */
(function () {
  const player = document.getElementById('player');
  const box = document.getElementById('player-box');
  if (!player || !box) return;
  const reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  function setActive(a) {
    document.querySelectorAll('.chap.active').forEach((x) => {
      x.classList.remove('active');
      x.removeAttribute('aria-current');
    });
    if (a && a.classList.contains('chap')) {
      a.classList.add('active');
      a.setAttribute('aria-current', 'true');
    }
  }

  function reveal() {
    const r = box.getBoundingClientRect();
    if (r.top < 0 || r.bottom > window.innerHeight) {
      box.scrollIntoView({ block: 'start', behavior: reduce ? 'auto' : 'smooth' });
    }
  }

  document.addEventListener('click', (e) => {
    const a = e.target.closest('a[data-t][target="player"]');
    if (!a) return;
    setActive(a);
    reveal();
  });

  // Deep link from the Detonations index: /films/ivy-mike/#t3288
  const m = /^#t(\d+)$/.exec(location.hash);
  if (m) {
    const a = document.querySelector('a.chap[data-t="' + m[1] + '"]');
    if (a) {
      const d = a.closest('details');
      if (d) d.open = true;
      player.src = a.href;
      setActive(a);
      reveal();
    }
  }
})();
