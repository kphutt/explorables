# Backlog

<!-- One line per entry: a title that says the task, then the next step. Written for a public
reader: no local paths, no personal data, no private tracker links, no unfixed security findings.
Move an entry to Done when it ships. When Done grows long, move its older entries to
archive/done-YYYY-MM.md (one file per month). -->

## Blocked

- **Rename the repository to explainables.** Blocked until 2026-12-02: the new name must be
  stable first, meaning the new host and the 301 from the old one have been stable for a few
  days. The site and the GitHub
  homepage already use the new name; only the repository name is left. Any Google
  Cloud resource recreated later takes the new name. Do these in order, one pull request each
  where code changes, and stop at the first failed proof:
  1. **Make the deploy identity's condition name-free** (infrastructure repository). Today the
     identity provider's condition lists two `workflow_ref` values built from the repository
     name. Add one attribute mapping, `attribute.deploy_workflow`: `"ci"` when
     `assertion.workflow_ref == assertion.repository + "/.github/workflows/ci.yml@refs/heads/main"`,
     `"rollback"` for `rollback.yml`, else `"other"`. The condition then requires
     `attribute.deploy_workflow in ["ci", "rollback"]`, beside the unchanged repository id, ref,
     environment and event clauses. This is not weaker: the repository id still pins the
     repository, and the token's `repository` claim is its current name, so the same two files
     on main are admitted and nothing else. Update the test that pins the condition. Proof
     before merge: the plan changes only the provider's attribute mapping and condition, in
     place. Rollback: revert and apply.
  2. **Prove deploys before the rename, under the old name.** After applying step 1, dispatch
     `ci.yml` on main: authentication must succeed and the smoke test pass. Also dispatch
     `rollback.yml` with `revision` set to the revision already serving 100% of traffic (a no-op
     by construction) and require it to succeed, so the rollback branch of the condition is
     proven too. Dispatch the second only when no deploy is queued, since both share one
     queue.
  3. **Confirm the review tooling outside this repository finds a repository by id, not name**
     (build it first if it does not).
     A name match with a different id must refuse, and a repository never onboarded still
     skips. Proof: its tests pass, and it finds this repository.
  4. **Rename:** `gh repo rename explainables -R kphutt/explorables`. Proof:
     `gh api repos/kphutt/explainables --jq .id` returns the id the repository had before.
     Re-read the `cloud-run` environment, the repository variables and branch protection.
  5. **Update the review tooling's per-repository record to the new name.** Proof: a test finds
     it under the new name.
  6. **Prove deploy and review under the new name.** Merge a trivial pull request. The deploy
     job's authentication must succeed and the smoke test pass. Dispatch `rollback.yml` again
     as the same no-op (revision already serving 100%) and require it to succeed. The review
     must have run automatically, and the merge tooling must find its record without skipping.
  7. **Update names that still say explorables:** the infrastructure repository's default
     repository variable, its seed script and the comments that name it (proof: the plan shows
     no change to the provider); this repository's `REPO` in `scripts/harden_github.py`,
     `SECURITY.md` and the sentence in `AGENTS.md` ("The header policy") that says the
     repository name keeps the old word; the repository link on the author's profile README.
  8. **Local cleanup:** point each clone's `origin` at `https://github.com/kphutt/explainables.git`.

## In progress

- **Move static-web-server off its beta.** It is on 3.0.0-beta.2, the only release that fixes
  GHSA-2fch-9x9r-mxmv. Next: move to 3.0.0-beta.3 once it is 7 days old (2026-11-18), which
  adds hardening for hidden files, OPTIONS requests and basic auth, or to 3.0.0 stable.
  kphutt.com's Dockerfile moves with it.
- **Remove explorables from kphutt.com's repository.** Next: merge kphutt.com's pull request
  that drops its old `explorables/` copy, its deploy jobs and its deployer's rights on this
  service, then apply it.

- **Keep the old name's redirect.** explorables.kphutt.com answers 301 to
  explainables.kphutt.com, checked on every deploy. Next: review it no earlier than 2027-12
  (`docs/decisions/0004-rename-to-explainables.md`).

## Done

- **Renamed the site to explainables.kphutt.com.** One deploy made the new name canonical and
  turned the old name into a 301 that keeps the path and query.

- **Tell IndexNow what each deploy changed**, as kphutt.com does, with this host's own key.
- **Live from this repository.** It is public, its settings are applied as code, and it
  deploys explainables.kphutt.com (first explorables.kphutt.com) with its own identity and image repository. The first
  deploy passed the live smoke test, and Lighthouse scores it 100 on performance,
  accessibility, best practices and SEO.
- **Serve readable source, no minification.** backup-power is served as written, and the npm
  toolchain is gone (`docs/decisions/0002-serve-readable-source.md`). Earlier, its readable
  sources were added beside minified files, which terser and then esbuild produced.
- **Moved from kphutt.com's repository**, with the landing page, the server config, the gate
  and its tests, the container smoke test, the blue-green deploy and the rollback workflow.
