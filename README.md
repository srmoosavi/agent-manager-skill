# agent-manager

**A skill that turns your coding agent into a manager: it plans the work, hands well-defined packages to cheaper or free AI workers, and accepts nothing it hasn't verified.**

[فارسی](README.fa.md) · MIT licence · stdlib Python, no dependencies

Your strongest model is also your most expensive one, and its context is the scarcest resource in the session. Most of a real job doesn't need it: boilerplate, tests from a spec, translations, data files, summaries of logs, searching a codebase. `agent-manager` teaches the main agent to keep the judgment work (decomposition, decisions, review, talking to you) and to route the rest to the cheapest worker that can do it well:

- **Claude subagents:** haiku and sonnet, through the Agent tool.
- **Agentic CLIs:** `claude`, `codex`, `gemini` and `copilot`, run headless.
- **OpenAI-compatible APIs:** OpenAI, Anthropic, Gemini, DeepSeek, Groq, OpenRouter, Mistral, Together, xAI and Qwen, or any gateway you add.
- **Local models:** LM Studio, Ollama, or any local OpenAI-compatible server.

It saves tokens without lowering quality because every package has an **acceptance check stated before it is sent**, and the manager runs that check and reads the diff itself before accepting anything.

## How it works

```
 you ──► manager (your main agent)
           │ 0. worth splitting?    1. discover workers    2. privacy gate
           │ 3. plan packages: owner, inputs, outputs, acceptance check
           │ 4. brief each worker (cold start, narrow, files out, 15-line report)
           ├──► subagent:haiku ──┐
           ├──► cli:codex ───────┤  in parallel, disjoint files
           ├──► api:deepseek ────┤
           └──► local:ollama ────┘
           │ 5. run each check yourself, read the diff → accept / retry once / escalate
           │ 6. integrate, run full checks, report; log the outcome to the track record
           ▼
          you
```

The main ideas:

- **Decide whether to split at all.** Delegation has a fixed cost. Small or tightly coupled work stays with the manager; large, separable, read-heavy or mechanical work goes out. ([Anthropic's multi-agent write-up](https://www.anthropic.com/engineering/multi-agent-research-system) found multi-agent runs use roughly 15× the tokens of a chat, so splitting has to earn its keep.)
- **Context firewall.** A cheap worker reads 50k tokens and returns 20 lines. Results go to files; only a short report comes back.
- **Cheapest tier whose failure the check would catch.** Escalate after a failure, not before. Always set the subagent model explicitly, or it may inherit the expensive one.
- **Verify, don't trust.** "Tests pass" is a claim. The manager runs the check and reads the diff, with a checklist of typical worker failures: invented APIs, weakened tests, scope drift, quietly dropped requirements.
- **Privacy gate.** Each project is set to `allow`, `local-only` or `ask` before any code goes to an external service. The script scans briefs and attachments for secrets and refuses to send them.
- **Track record.** Each outcome is logged (`worker`, `task class`, `ok/retry/fail`, `lesson`), so routing gets better on your own work over time.

## Install

Clone it into your skills folder.

**Claude Code (all projects):**

```bash
git clone https://github.com/srmoosavi/agent-manager-skill ~/.claude/skills/agent-manager
```

**One project only:**

```bash
git clone https://github.com/srmoosavi/agent-manager-skill .claude/skills/agent-manager
```

Other agents that read `SKILL.md` skills (the open Agent Skills format) can use the same folder. Put it wherever that agent looks for skills.

Requirements: Python 3.10+ for the scripts. You also need whichever workers you want to use. None of them is required, because Claude subagents work with no setup.

### Make it the default (optional)

Add this to `~/.claude/CLAUDE.md` (or a project's `CLAUDE.md`):

```markdown
## Agent manager
For any task with more than one step, use the `agent-manager` skill. You are the manager:
plan packages, brief workers, verify every result yourself (run the check, read the diff),
integrate, and talk to me. Delegate well-defined packages to the cheapest capable worker.
Never send secrets or personal data to external workers.
```

## Quick start

Ask your agent something like *"Use agent-manager to add CRUD endpoints and tests for the three new models"*, or just work as usual once it is the default. Under the hood the scripts do this:

```bash
python scripts/discover.py --ping                 # which workers are ready on this machine?
python scripts/delegate.py policy . allow         # this project's code may go to external APIs
python scripts/delegate.py run --worker api:deepseek --brief brief.md --file src/models.py --dry-run
python scripts/delegate.py run --worker api:deepseek --brief brief.md --file src/models.py --package crud
python scripts/delegate.py batch plan.json --parallel 4
python scripts/delegate.py note api:deepseek "tests from spec" ok "fine with a fixture example in the brief"
python scripts/delegate.py notes --task tests      # what worked before for this kind of task
python scripts/delegate.py ledger                  # calls, minutes, tokens, cost per worker
```

### Adding API keys

Put keys in environment variables or in `~/.agent-manager/keys.env`, one `NAME=value` per line, for example `DEEPSEEK_API_KEY=...`. Never put them in a repo. `discover.py` reports which variable supplies each key and never prints the value. See [references/providers.md](references/providers.md) for every provider and how to add your own gateway or local server.

## Files

| Path | What it is |
|---|---|
| [SKILL.md](SKILL.md) | The manager's playbook, loaded by the agent |
| [references/routing.md](references/routing.md) | Which worker for which package; shapes of work; fixed overheads |
| [references/brief-template.md](references/brief-template.md) | The work-package brief every worker gets |
| [references/review.md](references/review.md) | Checklist for reviewing a worker's output |
| [references/providers.md](references/providers.md) | Providers, key variables, custom gateways |
| [scripts/discover.py](scripts/discover.py) | Finds the CLIs, API keys and local servers on this machine |
| [scripts/delegate.py](scripts/delegate.py) | Runs packages (`run`, `batch`), privacy policy, ledger, track record |
| [scripts/common.py](scripts/common.py) | Config, keys, providers, secret scanner |

State lives in `~/.agent-manager/`: `config.json` (project policies and custom providers), `keys.env`, `workers.json`, `ledger.jsonl`, `notes.md`, and `runs/` and `results/` for transcripts and outputs. Set `AGENT_MANAGER_HOME` to move it.

## Safety notes

- External workers receive whatever is in the brief and the attached files, and agentic CLIs can read their whole working folder. Point them at the narrowest folder, or use `local-only` for sensitive projects.
- The secret scanner is a safety net based on patterns, not a guarantee. Keep secrets out of the repo in the first place.
- With `--edit`, CLI workers can change files and run commands in `--cwd`. Use it in a git working tree, so that you can review and revert the changes.

## Contributing

Issues and pull requests are welcome, especially new providers, CLI flag updates (they change often) and lessons about routing. Run the tests with:

```bash
python -m unittest discover -s tests -v
```

## Licence

[MIT](LICENSE)
