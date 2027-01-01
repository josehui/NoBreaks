# NoBreaks

Learns repeated tasks in mobile games and apps, runs them on a real Android phone without AI, and repairs them when the screen changes.
Two people contribute, each running agents on their own machine. What and why: `docs/prd.md`. How: `docs/design.md`.

- This repo is public. Game packs, screenshots of real apps and account details go to the private pack repo, never here.
- No code here may be written for one particular game.
- `tests/accept/` judges the work and is changed only in a `plan` PR.

<!-- harness:begin -->
## How work happens here
The repo is the only memory between sessions. Work is a graph of small tasks; each one says how to prove it is done.

| Need | Command |
|---|---|
| Where things stand | `scripts/harness status` |
| Take a task (or continue one) | `scripts/harness start [ID]` (`--resume`) |
| The gate | `bash scripts/check.sh` |
| Prove it | `scripts/harness verify` |
| Hand it over | `scripts/harness finish --note "what changed and why"` |
| Stuck: needs a decision, secret or money | `scripts/harness graph status <ID> needs-human --reason "question + your recommendation"` |
| The harness or environment is broken | `scripts/harness report "..."` |

- Whoever wrote a change does not approve it. A reviewer starts from a fresh context: `scripts/harness prompt reviewer`.
- `acceptance`, `verify`, `tier` and `deps` in `work/graph.json` change only in a PR labelled `plan`, because they
  define done; status is written to main by the commands above, never on your branch. Read the graph through `scripts/harness graph show <ID>`; the file is too big to be useful raw.
- `config/merge_policy.toml` decides who must approve; `scripts/harness explain` prints it. CI reads it from the
  base branch, so editing the rules in your own PR has no effect on that PR.
- A new dependency or a choice that is hard to reverse gets a short note in `docs/decisions/` (context, decision,
  consequences), so the next session does not reopen it.
<!-- harness:end -->
