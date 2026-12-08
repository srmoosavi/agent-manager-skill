# Reviewing a worker's output

Run the acceptance check yourself first. Then read the diff hunks and look for:

- **Invented APIs:** calls, fields or flags that don't exist in the versions in use. Grep the library, or run the code.
- **Weakened tests:** deleted asserts, `skip`, broadened expectations, mocks replacing the thing under test, tests that pass without exercising the change (break one line and see that a test fails).
- **Scope drift:** edits outside the owned files, reformatting of unrelated code, renamed public names, new dependencies.
- **Silent cuts:** a requirement quietly dropped; "TODO" or "not implemented" left in; exceptions swallowed; a feature behind a flag that is off.
- **Hard-coding:** values that should come from config or data; paths from the worker's machine; test-specific branches in production code.
- **Secrets and personal data:** in code, fixtures, logs or the report.
- **Text work:** placeholders (`%s`, `%(name)s`, `{x}`, HTML tags) kept intact; glossary terms followed; no mixed scripts or broken right-to-left text; meaning preserved (spot-check against the source).
- **Report vs. reality:** every claim in the report matches the files and the command output.
- **Overlap:** two parallel workers that solved the same thing twice, or in conflicting ways.

If anything is off, retry with the exact evidence: command output, file and line. If it fails again, escalate.
