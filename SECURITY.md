# Security

## Secrets

- Use `password_env`; inline YAML passwords are rejected.
- Never commit `.env`, real client MCP configuration, session manifests, source dumps, screenshots or `artifacts/`.
- The MCP process inherits the configured password variable. Protect the OS account and environment.
- The current `agent-desktop` interface passes the password and supplied field text in process command-line arguments. Local processes or administrators that can inspect command lines may read them; facade log redaction does not remove this OS-level exposure. Use a dedicated, least-privilege OS account and restrict local process inspection where possible.
- No credential or private source is sent to a hosted service by this package.

## Writes and ownership

UI input/click/table/dialog operations and optional BSL code execution can write business data. Use a test infobase and least-privilege credentials. Unknown navigation/write outcomes are not automatically retried.

The server is designed to control only its owned PID and windows. Do not attach it to another user's session.

## Local data

Source Intelligence reads a user-supplied configuration dump and returns source text as untrusted data. UI artifacts and source indexes remain local and can themselves be sensitive.

Report security issues privately to the repository owner rather than including credentials, internal addresses or source code in a public issue.
