# Shared assets

Files more than one page uses, served from `/assets/`. This folder is not an explainable: it
is not in the sitemap and holds no page (`scripts/check.py` fails if it does).

- `fonts/`: Inter and Space Grotesk, variable `woff2`, each beside its SIL Open Font License
  file. The landing page, the 404 page and every explainable load them from here, so a visitor
  downloads each font once.
- `favicon.svg`: the icon every page links to, so no browser falls back to `/favicon.ico`.
- `previews/`: the landing page's card images, one per explainable. Each card is an animated
  drawing made for the landing page, `<slug>.svg`, with a still twin, `<slug>-still.svg`, shown
  to visitors who prefer reduced motion. `backup-power.jpg`, cut from that explainable's own
  screenshot, is the share image of the landing page and of the backup-power page.
- The four card SVGs are generated, not drawn by hand. `scripts/make_card_previews.py` is their
  source: change it, then run `python scripts/make_card_previews.py` to rewrite them, and commit
  both. `python scripts/make_card_previews.py --check` fails if a committed SVG differs, and the
  unit tests run the same comparison, so CI and the pre-push hook catch a hand edit. To see what
  a card costs a browser sitting idle, `python scripts/measure_idle_cpu.py URL` (optional, needs
  Chrome or Chromium, standard library only).
- The card animations loop without stopping, so they are kept cheap: they move only by
  `animateTransform` with `calcMode="discrete"`, so the browser redraws a card only when its
  pose changes, a few times a second, instead of on every frame. Chromium redraws an
  `<animate>` of a plain attribute, such as `width`, on every frame even when it is discrete.
