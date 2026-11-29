# Shared assets

Files more than one page uses, served from `/assets/`. This folder is not an explainable: it
is not in the sitemap and holds no page (`scripts/check.py` fails if it does).

- `fonts/`: Inter and Space Grotesk, variable `woff2`, each beside its SIL Open Font License
  file. The landing page, the 404 page and every explainable load them from here, so a visitor
  downloads each font once.
- `favicon.svg`: the icon every page links to, so no browser falls back to `/favicon.ico`.
- `previews/`: the landing page's card images, one per explainable. `backup-power.jpg` is cut
  from that explainable's own screenshot.
  `super-element.svg` is an animated drawing made for the landing page, and
  `super-element-still.svg` is its still twin, shown to visitors who prefer reduced motion.
