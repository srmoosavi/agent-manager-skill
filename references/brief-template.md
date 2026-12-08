# Work package <id>: <one-line goal>

## Goal
<What must exist or be true when you are done. One short paragraph.>

## Context you need (read these; do not explore beyond them unless blocked)
- <path>: <why it matters>
- Facts already established: <versions, API quirks, decisions; e.g. "Odoo 20: use get_str, not get_param">

## Do
1. <step>
2. <step>

## Do not
- Touch files outside: <list or folder>
- Change tests to make them pass, add dependencies, commit, push, or contact external services <unless stated>
- Read or print secrets (.env, keys, config with passwords)

## Output
- Files: <exact paths>
- Format: <e.g. unified diff in a ```diff block / full file / JSON matching schema>

## Acceptance check (run it before you report)
`<command>` must <pass / print X>.

## Report (at most 15 lines)
What you changed (files), the check result, anything you could not do and why, and assumptions you made.
