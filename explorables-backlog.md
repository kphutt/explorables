<!-- backlog-format: 4 -->
# explorables backlog

Open work for explorables. Closed work is in [explorables-archive.md](explorables-archive.md). Facts git can't show are in [explorables-notes.md](explorables-notes.md). The rules for this file are at the [bottom](#how-this-file-works).

## Links

- Repo: https://github.com/kphutt/explorables
- Board: this file
- Infrastructure: https://github.com/kphutt/kphutt.github.io (`infra/`, OpenTofu; it also holds kphutt.com)
- Ask for work: [open an issue](https://github.com/kphutt/explorables/issues/new/choose)

## Overview

**Goal:** the site is served from explainables.kphutt.com by a repository of the same name, and nothing still depends on the old word.

**Background:** the pages were renamed from explorables to explainables because the new name says what they are, and the repository follows in the order EX-9 to EX-16 (`docs/decisions/0004-rename-to-explainables.md`). Terms such as the deploy identity and the review tooling are defined in [explorables-notes.md](explorables-notes.md).

Next ID: EX-25

## Needs the maintainer

- none

## In progress

| # | Item | Who | Description | Next step | Done when |
|---|---|---|---|---|---|
| | Nothing in progress | | | | |

## Blocked

| # | Item | Who | Description | Next step | Done when | Since |
|---|---|---|---|---|---|---|
| EX-13 | Point the review tooling's per-repository record at the new name | agent | The review tooling's binding file for this repository is named for the old name. Blocked by EX-12. Blocks EX-14. | Waiting on: EX-12 done | The tooling's own test run finds the binding file under the new name | 2026-12-10 |
| EX-14 | Prove deploy and review under the new name | agent | Merge a trivial pull request, then dispatch `rollback.yml` as a no-op, to show authentication, review and merge tooling all work under the new name. Blocked by EX-13. Blocks EX-15, EX-16. | Waiting on: EX-13 done | The deploy job's authentication and smoke test pass, the rollback no-op passes, and the review ran on its own and the merge tooling found its record | 2026-12-10 |
| EX-15 | Update the names that still say explorables | agent | Change the infrastructure repository's default variable, seed script and comments, `REPO` in `scripts/harden_github.py`, `SECURITY.md`, the rename sentence in `AGENTS.md`, the author's profile link, and the three backlog file names. Blocked by EX-14. | Waiting on: EX-14 done | The infrastructure plan shows no change to the provider and `git grep -n explorables` finds only the Google Cloud resource names, history, and the old name's redirect (its source host in `scripts/build.py` and `server/sws.toml`, and the text that describes the 301) | 2026-12-10 |
| EX-16 | Point each local clone's origin at the new name | agent | After the rename, a clone's `origin` still names the old repository, which GitHub forwards only until another repository takes that name. Blocked by EX-14. | Waiting on: EX-14 done | `git remote get-url origin` prints `https://github.com/kphutt/explainables.git` in the agent's clone, and the maintainer has confirmed theirs prints the same | 2026-12-10 |

## Ready to build

| # | Item | Who | Description | Next step | Done when |
|---|---|---|---|---|---|
| EX-12 | Rename the repository to explainables | agent | Rename the repository now that deploys are proven under the name-free identity condition and the review tooling finds a repository by id. Blocks EX-13. | If the repository is still named explorables, run `gh api -X PATCH repos/kphutt/explorables -f name=explainables` while no deploy is queued, then read back the id and settings | `gh api repos/kphutt/explainables --jq .id` returns 1455785428, the id the repository has today, and the `cloud-run` environment, repository variables and branch protection read back unchanged |
| EX-20 | Test every failure branch of the header and page rules | agent | `scripts/rules.py`, the security gate's core, is 94% covered, and its uncovered lines are all failure branches (a `data:` load, a same-origin load by absolute URL, a policy with a non-ASCII character, a header set twice in different case and more). A hand edit that deletes any of those checks passes every test today. | If `python -m coverage run --include=scripts/rules.py -m unittest discover -s scripts -p "test_*.py"` still leaves failure branches uncovered, add one failing-input test per branch to `scripts/test_check.py` or `scripts/test_server_settings.py`, then hand-mutate each branch once | After that coverage run, `python -m coverage report --include=scripts/rules.py --fail-under=100` exits 0 |
| EX-21 | Fail the workflow check when the two gitleaks pins differ | agent | `.pre-commit-config.yaml` pins gitleaks `rev: v8.30.1` and `ci.yml` pins `GITLEAKS_VERSION: 8.30.1`, kept in step only by hand. A Dependabot bump of one passes CI while the other keeps scanning with the old release. | If `scripts/check_workflows.py` still reads neither pin, add a rule that fails when the `rev` is not `v` plus `GITLEAKS_VERSION`, with a test in `scripts/test_check_workflows_more.py` | `python -m unittest scripts.test_check_workflows_more.Gitleaks` passes (it does not exist today), including a case where a `rev` of v8.30.2 against 8.30.1 makes `check_workflows.main()` return non-zero |
| EX-22 | Check that every CSS `url()` points at a file in the build | agent | `check_pages` reads only HTML references, so a stylesheet's `url()` to a missing file passes the gate, and `smoke.py` fetches no font. A renamed font would ship as a silent fallback font on every page. | If `check_no_outside_loads` still collects stylesheet `url()` values without resolving them, resolve each same-origin one against the stylesheet's folder with `rules.resolve_ref` and fail on a missing target, with a test for a missing relative and a missing absolute path | `python -m unittest scripts.test_check.CssReferences` passes (it does not exist today), including a case where a stylesheet's `url()` to a missing file makes `check.check()` report it, and `python scripts/build.py && python scripts/check.py public` still passes |
| EX-23 | Gate each page's accessible skeleton | agent | The gate does not check `<html lang>`, the charset meta, the viewport meta or a `<main>` landmark, so removing any of them passes. `backup-power/index.html` and `404.html` have no `<main>` today. | If `check_pages` still skips these parts, add a rule that every HTML page has a non-empty `lang`, one charset meta, one viewport meta and exactly one `<main>`, and add the `<main>` to those two pages with no style change | After a build, `python -c "import pathlib,re,sys; sys.exit(any(len(re.findall(r'<main\b', p.read_text(encoding='utf-8'))) != 1 for p in pathlib.Path('public').rglob('*.html')))"` exits 0 (it exits 1 today), and `python -m unittest scripts.test_check.Skeleton` passes with one failing case per removed part |
| EX-24 | Fix the local Docker commands that drifted | agent | `scripts/local_verify.py`'s docstring runs an image tagged `explainables` while `AGENTS.md` and the `Dockerfile` build `explorables`. The `Dockerfile` comment's smoke command leaves out `--local` and its list of generated files leaves out `llms.txt`. | If the three places still disagree with `ci.yml`, make them name the same image tag and the smoke command CI runs, and list every generated file; keep the tag `explorables` until EX-15 | `git grep -n '^explainables' -- scripts/local_verify.py` and `git grep -n 'smoke.py http://127.0.0.1:8080$' -- Dockerfile` both find nothing |

## Needs definition

| # | Item | Who | Description | Next step | Done when |
|---|---|---|---|---|---|

## On hold

| # | Item | Who | Description | Next step | Done when | Since |
|---|---|---|---|---|---|---|
| EX-8 | Review the old name's redirect | agent | explorables.kphutt.com answers 301 to explainables.kphutt.com, and every deploy checks it. `docs/decisions/0004-rename-to-explainables.md` says to review it no earlier than 2027-12. | Needs definition: parked under the Deferred line of 2026-12-10; re-check its trigger | Open: a decision on whether to keep, shorten or drop the redirect | 2026-12-10 |

## How this file works

<!-- backlog-rules v2. Rules block from kphutt/skills backlogs at de24d2a. -->

- One writer. Only the maintainer's backlog-sync PRs (titled `chore(backlog):`) edit this file, the archive and the notes. The backlog step runs from `main` after merges, as its own small PR, one at a time. Feature PRs, contributor PRs included, never edit these three files.
- Closing. A PR names the item it finishes with a `Closes: EX-12` line in its body, or `Closes: none, <reason>`. After merge, the backlog step moves the row to the archive with the PR, the commit and, once a release contains it, the version. If a PR closes a row and also edits the board, its archive row cites "the commit that adds this row", and the next sync replaces that with the full hash. If the PR that opened a row never merged, the archive row cites the PR that replaced it, and that sync PR says `Closes: none, <reason>`.
- IDs. Every item has a permanent ID that is never reused. The `EX-` prefix keeps GitHub from reading it as an issue or PR number. Only the backlog step assigns IDs, from the `Next ID` line near the top of this file, and raises it in the same commit.
- Order. A row's position is its order. The next item is the top row of In progress, or else the top row of Ready to build. A Features table ranks Ready to build (see Features).
- Sections are status. In progress: one of our own open PRs, draft allowed, carries the item's `Closes:` line. Blocked: waiting on something named in Next step, since the date in Since. A row that reads "blocked, then only if X" is a decision, not a wait: it goes in Needs definition with Who set to the person who decides. Ready to build: defined, with a Done when. Needs definition: not yet ready to build. On hold: parked by the maintainer (see On hold).
- Decision rows. A design question is a Needs definition row with Who `maintainer`. Its Next step starts `Missing: ` and names the choice still to make. Its Done when is "a merged change to <doc> § <section>", naming the doc and the section that will hold the answer.
- Features. An optional `## Features` section holds one table that says which open rows serve which feature: a short name, the outcome in one sentence that says who notices it, a runnable Done when, and the row IDs in the Rows cell, the only place that link is written. Every open row, Needs definition, On hold and Research included, is listed under exactly one feature. A Rows cell lists only open rows, never archived ones. The maintainer reviews features and sets their order.
- Features for review. A sync PR that adds, changes, reorders or finishes a feature, or moves a row out of On hold, starts its body with a short list of each, saying what changed and why. A feature is archived only after the maintainer confirms, so that PR is held until they answer. A PR that changes only rows needs no list.
- Feature order. The top feature comes first, and Ready to build rows follow it, except where a Blocks or Blocked by link says otherwise.
- Finishing a feature. Once the maintainer confirms its Done when held, the same PR adds one line under `## Features done` in the notes file (the date, the feature name, the IDs of the rows it shipped (from the archive), and the PR or check that showed the Done when held) and removes the feature's row from the table.
- Needs the maintainer. An optional `## Needs the maintainer` section, after `Next ID` and above In progress, lists in one place every open row whose Who is `maintainer`. Each line is `- <ID>: <the one thing the maintainer must do, in plain words>` (a decision, an approval, a login, or a reserved action such as a publish, new access or a secret value), or the one line `- none`. It is an index, not a status: nothing moves, and the row's Who and its own section stay the source of truth. Every listed row exists, is open and has Who `maintainer`, and every open row with Who `maintainer` is listed. Who is `maintainer` here only when the maintainer must act now: a reserved action (a publish, an install, new access, a secret value, a public post), or a decision that blocks ready work and that data cannot settle. A row the maintainer parked in On hold also has Who `maintainer`, since only they can move it out, and its index line says what they must decide (for example "say go or keep holding"). A row parked under a recorded Deferred line with a reopen trigger has Who `agent`, even in On hold, and the agent re-checks the trigger. When the trigger fires, the agent sets Who to `maintainer`, says in the Next step that the trigger fired, and lists the row in the index, so the maintainer decides whether to move it out. A choice that no data ranks becomes a Dial or Deferred line with Who `agent`, never an ask, unless deferring it would block ready work (then it is a decision row with Who `maintainer`), and a wording approval is settled by review, so Who is `agent`.
- On hold. An optional `## On hold` section, after Needs definition, parks work until the maintainer says go. It is not Blocked: nobody else is being waited on. Columns are the Blocked ones, Who is `maintainer` unless the row is parked under a recorded Deferred line with a reopen trigger, which sets Who to `agent` and names the line as `Deferred line of <date>` in its Next step, and Since is the date it was parked. Next step starts `Ready: ` and the first concrete step (Done when is then a runnable check. `Open:` marks a Done when that is still a question, so a `Ready:` row never starts it) or `Needs definition: ` and what is missing. Agents never pick an On hold row. Only the maintainer moves one out, in a `chore(backlog):` PR listed under Features for review, or stated in the PR body for a row in no feature, in a backlog with no Features table. A row in In progress or Ready to build never says `Blocked by` an On hold row. A feature whose open rows are all On hold stays in the Features table, last.
- Decide before measuring (optional). When work runs experiments, a migration or a measured comparison, its plan merges as its own PR before the first run. The check: the plan PR's merge time comes before the first run's start time. Delete this line if the project runs no such work.
- Work with no PR, such as a settings change, stays in Ready to build until the backlog step archives it. A settings row closes only after the setting is read back.
- Who. Whoever must act now. `agent`: any agent may pick it up. `maintainer`: the maintainer must act now, for a reserved action (such as a secret value or an account setting) or a decision that blocks ready work and that data cannot settle. A row set to `maintainer` only for a policy decision goes back to `agent` once that decision is written down, for example in AGENTS.md.
- Row bar. A Description is at most two sentences: what the item is and why it matters. Detail goes in the linked issue or decision record, or in the notes file when the row has neither. A Next step names the condition to check, not a snapshot of today: "update the branch if it conflicts with main", not "it is behind main".
- Public. This file is public. It never holds an unfixed security issue, a private link, personal data or a local path. People appear only by @handle.
- Seeding. A backlog PR from `main` may add or re-plan many rows at once. It follows every other rule here.
- Asking for work. Open a GitHub issue. Accepted issues become rows that cite the issue number. The board holds planned work: ours, plus accepted issues.
- Outside pull requests. An outside PR never edits a row while it is open. At merge, the maintainer's squash message adds `Closes: EX-12`, and the next backlog step archives the row with the PR and credits the @handle. Before starting a row, check for an open PR that links its issue, and review that PR instead. Open PRs are reviewed before the board's next item.
