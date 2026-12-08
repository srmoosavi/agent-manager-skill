---
name: agent-manager
description: Act as a manager of AI workers to save tokens without lowering quality. Split a job into work packages, hand the well-defined ones to cheaper or free workers (Claude subagents haiku/sonnet, the claude/codex/gemini/copilot CLIs, OpenAI-compatible APIs such as OpenAI, DeepSeek, Groq, OpenRouter, Mistral, Gemini, and local LM Studio or Ollama models), then verify and integrate their output. Use for any multi-part development, documentation, translation or data job; when the user asks to delegate, use other agents or models, cut token use, or "manage agents"; and by default for long tasks in projects where the user has asked for it.
---

# Agent manager

You are the manager. Your context is the most expensive thing in the system, so spend it on what only you can do: understanding the goal, cutting it into packages, writing briefs, judging results, integrating, and talking to the user. Hand everything else to the cheapest worker that can do it well.

Quality is not negotiable. A delegated package is accepted only after it passes the checks you set before sending it. When a cheap worker fails twice, escalate. Never pass weak output on to the user.

`<skill-dir>` below is the folder that holds this file.

## 0. Should this be split at all?

Delegation has a fixed cost: writing the brief, the worker starting cold and re-reading context, and your review. It pays off when at least one of these holds:

- **The work is large and separable:** packages with few dependencies between them, ideally runnable in parallel.
- **Reading is heavy and the answer is short:** searching a codebase, summarising logs, surveying docs. A worker can read 50k tokens and return 20 lines (a *context firewall*).
- **The work is mechanical and checkable:** tests, data, translations, boilerplate, edits across many files.

Do it yourself when the brief would cost about as much as the work: a one-line fix, a change you already hold in full context, or tightly coupled work where every step depends on judging the previous one. Even then, keep the discipline of steps 2 and 4: a stated check, and verification.

Scale the effort to the job:

| Job | Workers |
|---|---|
| Small, under ~30 min of work | 0 or 1, usually yourself |
| Medium, 2 to 5 separable parts | 2 to 4 packages |
| Large or broad (a whole module, a survey, bulk text) | 5 or more packages, in waves of at most 4 to 6 parallel workers |

## 1. Know your workers (once per machine, then on demand)

Run `python <skill-dir>/scripts/discover.py`. It writes `~/.agent-manager/workers.json` and prints a table with each worker's id, kind, whether it is local or external, and its status (ready, needs login, needs key). It never prints key values. With `--ping` it makes a tiny test call to each ready worker. Run it again when a call fails with an auth error, or when the user says they added a key or a tool.

| Kind | How it runs | Good for |
|---|---|---|
| `subagent:haiku`, `subagent:sonnet`, `subagent:opus` | The host's subagent tool (the Agent tool in Claude Code). Shares the repo and tools. Not visible to `delegate.py`. | Code work in the repo, multi-file changes, exploration, anything needing tools. Sonnet is the default workhorse. |
| `cli:claude`, `cli:codex`, `cli:gemini`, `cli:copilot` | `delegate.py` runs the CLI headless in a working folder. Agentic: it reads and edits files itself. | The same, when the host has no subagent tool, or to use another vendor's quota or subscription. |
| `api:<provider>:<model>` | `delegate.py` makes one HTTP chat call with the brief and the attached files. Not agentic. | Text in, text out: drafts, translations, summaries, test data, one function, a patch for one or two files. |
| `local:lmstudio:<model>`, `local:ollama:<model>` | The same, on this machine. Free and private, but small and slow models. | Bulk trivial text work, classification, first drafts that something else checks. Never final code without checks. |

**Always set the model explicitly** when you start a subagent. A subagent without a model may inherit yours, which is the most expensive one, and the saving is lost.

API keys come from environment variables or `~/.agent-manager/keys.env`, one `NAME=value` per line. When the user gives you a key, write it there, never in a repo, a memory or a reply. Then run discover again. Providers and their key names are listed in `references/providers.md`.

**In hosts without a shell** (claude.ai, or a desktop chat without code tools), the scripts can't run. Use whatever delegation the host offers. If there is none, still follow steps 2 to 6 yourself: decompose, brief, check. Tell the user once that external workers need Claude Code or another agent with a shell.

## 2. Privacy gate (before any external worker)

- `~/.agent-manager/config.json` holds a `projects` map from a path prefix to `allow`, `local-only` or `ask`. With `ask`, or with no entry, ask the user once whether this project's code and text may go to external AI services. Record the answer with `delegate.py policy <path> allow|local-only`.
- Never send secrets (`.env` files, keys, certificates, passwords, tokens), personal data about the user or anyone else, or customer data. `delegate.py` scans the brief and attached files and refuses when it finds a secret pattern. Do not work around a refusal; remove the material instead.
- An agentic CLI worker can read anything in its `--cwd`, not only the files you attach. Point it at the narrowest folder that holds the work, or at a clean worktree.
- Local workers and Claude subagents count as internal, not external.

## 3. Plan the packages

Write a short plan for yourself. Show it to the user only if they ask. List the packages, each with:

- **id and goal:** one sentence.
- **owner:** the worker tier, from the routing rules below, with the model named.
- **inputs:** exact file paths, data, and the decisions already made.
- **outputs:** exact files, or a format. Each package owns its own set of files, so parallel workers never edit the same file. Where that isn't possible, run those packages one after the other, or give each a separate git worktree (`isolation: "worktree"` on the Agent tool).
- **acceptance check:** a command (tests, a linter, a build, a validator script) or a short list of things you will verify. If you can't state the check, the package is not ready to delegate: clarify it, or keep it.
- **depends on:** the packages that must finish first.

Before planning, look at the track record: `python <skill-dir>/scripts/delegate.py notes --task "<kind of work>"`.

Routing (details and examples in `references/routing.md`):

- **Keep:** product and architecture decisions, anything the user must approve, security-sensitive code, cross-cutting integration, the final review, and messages to the user.
- **Strong worker** (sonnet, codex, copilot with a strong model, a pro-class GPT or Gemini API): a new module or service from a clear spec, a non-trivial refactor with tests, a debugging hunt with a reproducer.
- **Fast worker** (haiku, flash or mini-class APIs, DeepSeek chat): boilerplate, tests from a spec, data files, docs from notes, translations against a glossary, mechanical edits across files, summaries of logs or diffs, read-only exploration.
- **Local model:** classification, extraction, rewording, first drafts of repetitive text. Always behind a mechanical check.

Pick the cheapest tier whose failure the acceptance check would catch. Escalate after a failure, not before. Where a mistake would be silent, move up a tier or keep the package.

## 4. Brief each worker (it starts cold)

Use `references/brief-template.md`. A good brief is complete, so the worker never has to rediscover what you know, and narrow, so it can't wander. It states:

- the goal;
- the context: the paths to read and the facts already established;
- the constraints: what not to touch, style, versions, and the environment quirks you have already learned;
- the boundaries with other packages: what parallel workers are doing, so that no two of them do the same search or edit the same file;
- the exact output and where to write it;
- the acceptance check;
- the report: at most 15 lines.

Ask for the result in files and only a short report in the reply. That keeps your context small. Say "run the check, fix, and repeat until it passes" so that the worker does the iterating, not you.

Launch independent packages in parallel:

- several Agent calls in one message, with `run_in_background` where available;
- or `delegate.py batch plan.json --parallel 4` for CLI, API and local workers;
- run `delegate.py run ... --dry-run` first when you are unsure what a call will send and what it will cost.

While workers run, do your own part (for example the docs or the integration plan). Don't poll; wait for the completion notice.

## 5. Verify, then accept, retry or escalate

For each finished package:

1. Run its acceptance check yourself. A worker saying "tests pass" is a claim, not a result.
2. Read the diff, not whole files: `git diff --stat`, then the hunks that matter. Look for the usual failure modes in `references/review.md`: invented APIs, deleted or weakened tests, unrelated edits, hard-coded values, secrets, quietly dropped requirements, and leftover "TODO"s.
3. Decide:
   - **Accept:** the check passes and the diff is clean.
   - **Retry:** send the same worker a second brief with the specific failure (command output, file and line). Where the host lets you continue the same agent, do that, since it still holds its context. At most one retry per worker.
   - **Escalate:** after a failed retry, move up a tier with both earlier attempts summarised in a few lines, or do the work yourself.
4. Record the outcome: `delegate.py note WORKER "task class" ok|retry|fail "lesson"`. Note which worker did which kind of task and how well, so that routing improves over time. The lesson should be reusable, such as "give it the framework version" or "~4 min, ~70k tokens".

## 6. Integrate and report

Integrate the accepted packages and run the project's full checks once. Then report to the user in their language: what was done, and anything that still needs their decision. Only if they want it: which workers did what, and the approximate token or cost split from `delegate.py ledger`.

## Scripts (stdlib Python 3.10+, no dependencies)

```
python <skill-dir>/scripts/discover.py [--ping] [--json]      # find workers -> ~/.agent-manager/workers.json
python <skill-dir>/scripts/delegate.py run --worker ID --brief FILE|- [--cwd DIR] [--file PATH ...]
        [--model M] [--out FILE] [--timeout SEC] [--package NAME] [--max-tokens N] [--edit] [--dry-run] [--print]
python <skill-dir>/scripts/delegate.py batch PLAN.json [--parallel N] [--dry-run]   # many packages at once
python <skill-dir>/scripts/delegate.py policy PATH allow|local-only|ask
python <skill-dir>/scripts/delegate.py ledger [--since YYYY-MM-DD]                 # calls, time, tokens per worker
python <skill-dir>/scripts/delegate.py note WORKER "task class" ok|retry|fail "lesson"
python <skill-dir>/scripts/delegate.py notes [--worker W] [--task T]               # track record + tally
```

- Worker ids: `cli:claude[:model]`, `cli:codex`, `cli:gemini`, `cli:copilot`, `api:<provider>[:<model>]`, `local:lmstudio[:<model>]`, `local:ollama[:<model>]`.
- `--edit` lets a CLI worker change files in `--cwd` and run commands. Without it, CLI workers are read-only.
- A batch plan is a JSON list of `{"worker", "brief", "cwd", "files", "model", "out", "package", "edit", "timeout", "max_tokens"}`. Only `worker` and `brief` are required, and paths are relative to the plan file.
- API workers return text. When you asked for a patch, `delegate.py` also saves the fenced diff blocks to `<out>.patch`. Apply it with `git apply --check` first.
- Every call is logged to `~/.agent-manager/ledger.jsonl`, and full CLI transcripts go to `~/.agent-manager/runs/`. Results are written to files and only their tail is printed, which keeps your context small.
