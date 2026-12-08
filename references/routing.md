# Routing: which worker for which package

Ask three questions about each package:

1. **Ambiguity:** is the spec complete, or will choices be made along the way? Choices stay with you or a strong worker.
2. **Blast radius:** what breaks if it is subtly wrong? Money, security, data loss or legal output stay with you or a strong worker, and you review them line by line.
3. **Verifiability:** can a command prove it right (tests, build, schema validation, a checker script)? The more mechanical the check, the cheaper the worker can be.

| Package | First choice | Then | Check |
|---|---|---|---|
| New module or service from a written spec | subagent:sonnet / cli:codex / cli:copilot (strong model) | opus or you | its own tests plus your integration test |
| Tests for existing code | subagent:sonnet or haiku | sonnet | tests run; mutate one line to see that they fail |
| Mechanical edit across many files (rename, API migration) | subagent:haiku / api fast model with patch | sonnet | build, tests, `git diff --stat` matches the expected files |
| Boilerplate (views, CRUD, config, Dockerfile from an example) | haiku / api fast | sonnet | build or install, lint |
| Translation with a glossary (po files, UI strings) | api fast model (DeepSeek, flash, mini) or haiku | sonnet | glossary checker, placeholder check, your spot-check of 10% |
| Docs from notes or code | haiku / api fast | sonnet | you read the summary and headings, check facts against the code |
| Sample or test data | haiku / api fast / local | sonnet | loader script runs, constraints hold |
| Summaries of logs, diffs, long files | local model / haiku | — | used only as a pointer; you confirm before acting |
| Codebase exploration ("where is X handled", "which files use Y") | read-only subagent:haiku (Explore-type agent where the host has one) | sonnet | you open the 2 or 3 files it points to |
| Research of a library or API | subagent with web access | you | sources cited; you verify the key facts |
| Debugging with a reproducer | sonnet / codex | opus or you | the reproducer passes, with no new failures |
| Architecture, data model, security, anything the user approves | **you** | — | — |

Cost order from cheapest to most expensive: local, free-quota CLI (copilot within the subscription), fast API, haiku, sonnet or strong API, opus, you. Your own context counts most because everything stays in it. A worker's 50k tokens that come back as a 10-line report are cheaper than you reading 5k tokens of files.

Do not delegate when writing the brief costs more than doing it: a one-line fix, or a change you already hold in full context.

When unsure between two tiers, pick the cheaper one if the acceptance check would catch its failure, and escalate after a failure, not before. When the check is weak (prose quality, design taste, subtle logic), pick the stronger one.

## Shape of the work

- **Parallel:** split by files or by topic, never by step of the same file. 4 to 6 workers at once is plenty; more often costs more in review than it saves.
- **Sequential pipeline:** when package B needs A's output, give B the paths of A's files, not a copy of A's report through you.
- **Fan-out and reduce:** for surveys or bulk text, many cheap workers each write a file, and one worker (or you) merges them. Ask every worker for the same output format so that the merge is mechanical.
- **Coupled work** (each step depends on judging the last): don't split it. One strong worker, or you.

## Fixed overheads to keep in mind

- Subagents without an explicit `model` may inherit the manager's model, which is the most expensive. Always set it.
- `cli:claude`: every call carries about 100k+ tokens of Claude Code's own context, mostly read from cache, so cheap but not free. Batch small tasks into one package instead of many tiny calls. Inside Claude Code, prefer the Agent tool.
- Agentic CLIs (`cli:copilot`, `cli:codex`) take about 1 to 3 minutes even for tiny tasks. Use them for packages that are worth that time, and run several in parallel.
- API workers have no tools. Put everything they need in the brief or in `--file`, and keep the files small.
