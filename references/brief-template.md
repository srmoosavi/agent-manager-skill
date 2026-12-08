# Work package <id>: <one-line goal>

## Goal
<What must exist or be true when you are done. One short paragraph. Say why, too: a worker that knows the purpose makes better small decisions.>

## Context you need (read these; do not explore beyond them unless blocked)
- <path>: <why it matters>
- Facts already established: <versions, API quirks, decisions; e.g. "the project uses Django 5.1; settings live in config/settings/base.py; use the existing `money()` helper, not float">

## Boundaries
- Other packages running in parallel: <id: what it owns>. Do not edit their files or repeat their work.
- You own only: <files or folder>.

## Do
1. <step>
2. <step>
3. Run the acceptance check; fix and repeat until it passes.

## Do not
- Touch files outside the ones you own.
- Change or delete tests to make them pass, add dependencies, commit, push, or contact external services <unless stated>.
- Read or print secrets (.env, keys, config with passwords).
- Guess at an API you cannot see: say so in the report instead.

## Output
- Files: <exact paths>
- Format: <e.g. unified diff in a ```diff block / full file / JSON matching schema>

## Acceptance check (run it before you report)
`<command>` must <pass / print X>.

## Report (at most 15 lines)
- Files changed
- Check result (last lines of its output)
- What you could not do and why
- Assumptions you made, and any suspected problems you noticed but did not fix
