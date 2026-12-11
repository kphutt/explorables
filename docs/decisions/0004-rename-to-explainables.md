# Rename the site to explainables.kphutt.com

## Status
Accepted. Changes the origin named in 0001 and 0003. 0001 is left as written, as a record of
its time.

## Context
The pages were called explorables, after the genre name "explorable explanations". They
already describe themselves as interactive explainers you can play with. The new name says
the same thing as that description.

The pages were already linked and submitted to search engines under
`explorables.kphutt.com`, so the old name cannot just stop answering.

## Decision
The site is served from `explainables.kphutt.com`, and visible text calls the pages
explainables. One deploy made the new name canonical everywhere the build and pages name it
(`ORIGIN` in `scripts/build.py`, canonical and Open Graph URLs, JSON-LD, the sitemap,
robots.txt, llms.txt, IndexNow and the `connect-src` URL) and turned the old name into a
redirect, so the two names never both served the pages.

`explorables.kphutt.com` stays mapped to the same Cloud Run service. `server/sws.toml` answers
every path on it with a 301 to the same path on the new name, and the server keeps the query
string. The rule matches the Host header, so it costs nothing: no second service, no load
balancer, no Cloudflare proxy. `scripts/check.py` holds `[[advanced.redirects]]` to exactly
`REDIRECTS` in `scripts/build.py`, and `scripts/smoke.py` checks the 301 against the container
before a deploy and against the live old name after it.

Google Cloud resource names (the `explorables` service, image repository, deployer and the
OpenTofu addresses that manage them) keep the old word. Renaming them means recreating them,
which risks the live site to change names nobody sees. The GitHub topic
`explorable-explanations` stays, since it is how people find the genre. The repository name
changes later, once nothing that deploys or reviews it depends on the name.

## Consequences
- Old links, bookmarks and search results land on the same page on the new name.
- The old name is kept indefinitely. Its certificate is checked on every deploy (more than 14
  days left) as well as by the uptime check. Review it no earlier than 2027-12.
- A 301 from this server image carries none of the custom headers. It has no body, Google's
  front end already sends http:// to https://, and browsers keep the HSTS pin they hold for
  the old name, so nothing is exposed.
  That sentence no longer holds. Update with server 3.0.0-beta.5: the catch-all header rule has
  `scope = "all"`, so the 301 now carries the same headers, HSTS included, and
  `scripts/smoke.py` requires its Strict-Transport-Security.
- The deploy candidate's run.app URL cannot test the Host rule, because Google's front end
  routes by Host. The local container in CI can, with a Host header.
- Rolling back is a revert pull request, which deploys forward through the full gate. The
  rollback workflow smoke-tests against main's `ORIGIN`, so it refuses a revision from before
  the rename unless its smoke test is skipped.
