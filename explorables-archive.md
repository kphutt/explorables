<!-- backlog-format: 4 -->
# explorables archive

Closed work, newest first. Open work is in [explorables-backlog.md](explorables-backlog.md). Only the maintainer's backlog-sync PRs (titled `chore(backlog):`) edit this file. The Release column is optional: a repo that does not tag releases leaves it out.

| # | Closed | Item | What wrapped up | Shipped in |
|---|---|---|---|---|
| <a id="ex-6"></a>EX-6 | 2026-12-11 | Move static-web-server to 3.0.0-beta.5 | The image is on 3.0.0-beta.5 by version and digest, and the old name's 301 now carries the catch-all headers, HSTS included. | [#17](https://github.com/kphutt/explorables/pull/17) ([57cd541](https://github.com/kphutt/explorables/commit/57cd541d2aab748a6abfbbc2d0258158e7043f67)) |
| <a id="ex-5"></a>EX-5 | 2026-11-29 | Rename the site to explainables.kphutt.com | One deploy made the new name canonical and turned the old name into a 301 that keeps the path and query. | [#7](https://github.com/kphutt/explorables/pull/7) ([3aa75be](https://github.com/kphutt/explorables/commit/3aa75be37fc59dc119a6881db775dfd0c8291299)) |
| <a id="ex-4"></a>EX-4 | 2026-11-12 | Tell IndexNow what each deploy changed | A deploy step submits the changed URLs with this host's own key, as kphutt.com does. | [#1](https://github.com/kphutt/explorables/pull/1) ([96f9e88](https://github.com/kphutt/explorables/commit/96f9e88f6bd71eb110e0de0f79b4537fa972e096)) |
| <a id="ex-3"></a>EX-3 | 2026-11-12 | Go live from this repository | The repository is public, its settings are applied as code, and it deploys the site with its own identity and image repository. The first deploy passed the live smoke test, and Lighthouse scored it 100 in all four categories. | [#1](https://github.com/kphutt/explorables/pull/1) ([96f9e88](https://github.com/kphutt/explorables/commit/96f9e88f6bd71eb110e0de0f79b4537fa972e096)) |
| <a id="ex-2"></a>EX-2 | 2026-11-12 | Serve readable source, no minification | backup-power is served as written and the npm toolchain is gone (`docs/decisions/0002-serve-readable-source.md`). | [a295c38](https://github.com/kphutt/explorables/commit/a295c38babf97dc3a43db7f11d9997b6d83faf7a) |
| <a id="ex-1"></a>EX-1 | 2026-11-12 | Move explorables out of kphutt.com's repository | The landing page, server config, gate and its tests, container smoke test, blue-green deploy and rollback workflow moved here. | [9af1c03](https://github.com/kphutt/explorables/commit/9af1c03fc6a8b3d235523aee15e2ff7a93aa78b8) |
