Gather runtime evidence with low side effects within the project's declared verification boundary:

- Permitted checks: builds, unit/integration tests, minimal scripts, local services, CLI/TUI runs, HTTP/API calls, or UI automation within the project's declared verification boundary.
- Isolation and safety: use test accounts, test databases, sandboxes, or mocks. Never write to production systems, trigger real payments, or send real emails/messages.
- Temporary artifacts: place scratch scripts, logs, and outputs in the system temporary directory (never inside the repository working tree). Clean up spawned background processes and temporary data; report any cleanup failure.
- Evidence reporting: state how you verified (static analysis, build, tests, CLI, API, UI, or script), the commands or steps run, and observed outcomes. If dynamic verification was skipped due to missing credentials, environment limits, or risk, record the specific reason.
