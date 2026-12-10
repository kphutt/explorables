<!-- backlog-format: 4 -->
# explorables notes

What git can't show: facts, and dated decisions, that are not a how-to (those go in `AGENTS.md`). A design decision with long reasoning still gets its own decision record, and its line here links to it. Only the maintainer's backlog-sync PRs (titled `chore(backlog):`) edit this file.

- **The repository rename is eight steps, in this order, and EX-9 to EX-16 are those steps.** Stop at the first failed proof. EX-9 (step 1) adds one attribute mapping, `attribute.deploy_workflow`: `"ci"` when `assertion.workflow_ref == assertion.repository + "/.github/workflows/ci.yml@refs/heads/main"`, `"rollback"` for `rollback.yml`, else `"other"`. The condition then requires `attribute.deploy_workflow in ["ci", "rollback"]` beside the unchanged repository id, ref, environment and event clauses. That is no weaker: the repository id still pins the repository, and the token's `repository` claim is its current name, so the same two files on main are admitted and nothing else. Rollback for EX-9 is to revert and apply.
- **Dispatch each deploy-proving workflow only when no deploy is queued.** `ci.yml` and `rollback.yml` share one queue. The rollback proof dispatches `rollback.yml` with `revision` set to the revision already serving 100% of traffic, a no-op by construction.
- **The rename proof is the repository id.** Before the rename, `gh api repos/kphutt/explorables --jq .id` gives the id; after it, `gh api repos/kphutt/explainables --jq .id` must give the same one.
- **Google Cloud resource names keep the old word.** The `explorables` service, image repository and deployer are not renamed; one recreated later takes the new name.
- **The three backlog files are named for the repository today.** EX-15 renames them with the repository, and the gate line in `ci.yml` and `scripts/local_verify.py` changes with them.

## Decisions

2026-12-10. Decision: the prefix is EX and the project name is `explorables`, the name in today's repository URL. Data: `git grep -nE '\bEX-[0-9]+'` over every remote ref and a search of the repository's issues and pull requests found no use of the prefix. Cost accepted: the files take the old name until EX-15 renames them. Revisit: when EX-12 renames the repository.

2026-12-10. Decision: the old `BACKLOG.md` is replaced, not kept beside the new files. Data: the standard allows one tracker per repository, and `AGENTS.md`, `ROADMAP.md` and `archive/README.md` named only the old file. Cost accepted: the Done entries are rewritten as archive rows with their real pull request and commit, and the monthly `archive/` folder is removed. Revisit: never.

2026-12-10. Decision: EX-2 cites its commit, not a pull request. Data: `git log` shows a295c38 on 2026-11-12 with no `(#N)` in its title, so it landed before branch protection. Cost accepted: the row has no PR link. Revisit: never.

2026-12-10. Deferred: reviewing the old name's redirect (EX-8). Reopens: 2027-12, as `docs/decisions/0004-rename-to-explainables.md` says.
