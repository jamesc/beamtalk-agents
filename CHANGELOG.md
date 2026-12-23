# Changelog

## Unreleased

### Changed

- **Breaking: `CodexClient` no longer gives its agent full access.** By default
  commands run in Codex's sandbox: they can write in the workspace only, not in
  `/tmp`, and have no network. What Codex asks for beyond that is denied, the
  tools of MCP servers included. Before, every turn ran with
  `dangerFullAccess`.
  - To keep full access, add `"sandbox" => "danger-full-access"` to the config.
  - To allow single commands or MCP tools, list them in `"allowedCommands"` and
    `"allowedMcpTools"`.
  - Codex's own MCP servers, hooks, plugins, apps, web search and `notify` are off
    unless the sandbox is `"danger-full-access"`.
  - `startSession` fails with the new kind `unsafe_configuration` if Codex can't be
    held to this. The likeliest reason is a file in `~/.codex/rules`;
    the error names it.

### Added

- `CodexClient` takes `"sandbox"`, `"approvalPolicy"`, `"allowedCommands"` and
  `"allowedMcpTools"` (see the README, "What an agent may do").
- An event `permission_denied` for each request of Codex that is denied, with the
  fields of the one of `ClaudeBackend`.

### Fixed

- `SessionOptions` and `CodexPolicy` hide their secrets (`env`, `mcpServers`, the allowed
  commands) wherever Beamtalk shows them, also in the state or crash report of another
  actor that holds one. `printString` of a `CodexPolicy` now shows its fields, with
  `[redacted]` for the commands.
- Codex didn't understand the answer with which `CodexClient` approved a request,
  and took it for a refusal (seen with 0.179.0). Approvals now work.
- A request from Codex that `CodexClient` doesn't know, or that came while it waited
  for an answer of its own, was left without an answer. It is now refused or answered.
