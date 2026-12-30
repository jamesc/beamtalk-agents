# Changelog

## 0.7.0

### Added

- `ClaudeBackend` has a config key `"sandbox"`: the agent's commands run in Claude Code's own sandbox,
  without a question. The session doesn't start unless the CLI confirms it. Each session has a
  temporary directory of its own, and what its commands left running ends with it. Without the key
  nothing changes. The README has the keys, under "Commands in a sandbox" (BT-7530). It also says
  which directories are refused, what holds for git worktrees, and when to give `"mcpConfigDir"`.
- The error kind `sandbox_unavailable` in `ClaudeError`.

### Changed

- When `ClaudeBackend` refuses a tool, the agent is told what to do instead, or that another form
  doesn't help. It was "Denied by policy." before (BT-7530).
- This version needs Beamtalk 0.12.0 or later (`min-beamtalk`), and until that is released a nightly
  build. 0.6.0 says 0.10.0, but Beamtalk 0.11.2 can't compile it.

## 0.6.0

### Added

- `DuoBackend`, type `duo`: GitLab Duo's CLI (`duo acp`) as an agent that only reads. It runs in
  Duo's plan mode and sandbox, every question is refused, and it doesn't start without them.
  It takes no token, says nothing about tokens used (`usage` is empty), and resumes only a
  session whose last turn ended normally. Nothing uses it unless a config names it. The README
  says what it needs, and `scripts/check_duo.py` checks that with your own `duo` (BT-7394).
- `BackendRegistry standard` has `duo` as a third type. If you registered your own under that
  name, it still replaces the built-in one.
- Known limits of `DuoBackend`: it runs on macOS and Linux only; a turn that didn't end normally
  can't be resumed; and with a GitLab before 19.2 only the refused question keeps Duo from
  running git, `push` included.

### Fixed

- `ClaudeBackend` and `CodexClient` keep what the agent says out of crash reports in some more
  places: 15 of their methods were missing in `secretSelectors`.

## 0.5.0

### Added

- A message while the agent works: `steer:` and `steer:pictures:` of `ClaudeBackend` give it to
  the turn that runs, and answer its id. The events `message_read` and `message_taken_back` say
  what became of it. `takeBack:` takes an unread one back, `unreadMessages` has those that were
  not read, and `canSteer` says whether it is possible now. The turn ends when no message is unread.
  `CodexClient` answers `unsupported`. Without `steer:` nothing changes.
- The protocol `Steerable` for these. `AgentBackend` is as it was.
- The error kinds `no_turn` and `unknown_message`, and `unsupported` in `ClaudeError`.

### Changed

- The helpers of the two backends are now `internal`: `CliText`, `ConfigCheck`, `LogSafe`,
  `PrivateFile` and `StderrTail`. The compiler refuses their names in another package (E0401).
  A project that uses one of them has to replace it before it takes 0.5 (BT-7390).

## 0.4.0

### Added

- `ClaudeBackend askMcpStatus`: asks Claude Code which MCP servers the session has and which
  of their tools are declared as reading only. The answer is an `mcp_status` event, and from then
  on a `permission_request` about a tool of an MCP server has the field `"read_only"`. A
  tool that declares nothing counts as writing. It is the server's own word and no proof.
  Without the call nothing changes.
- `CodexClient askMcpStatus` answers an error of the new kind `unsupported`.
- Pictures with a question: `startTurn:prompt:pictures:title:` takes a list of `AgentPicture`,
  each the bytes of a picture and its media type. `ClaudeBackend` sends PNG, JPEG, GIF and
  WebP. What can't be sent is refused with the new kind `invalid_picture` before anything is
  sent; `ClaudeBackend problemInPictures:` tells it beforehand. `CodexClient` answers
  `unsupported`. `startTurn:prompt:title:` is as it was.

## 0.3.0

### Changed

- **Breaking:** a config with a key that the backend doesn't know, or with a value of the
  wrong type, no longer starts a session. `startSession` fails with the kind
  `invalid_option`, and the error names the key. Before, an unknown key was dropped, so with
  a misspelt `"allowedTools"` or `"cleanEnv"` the agent had more than was meant.
  - Remove keys of your own from the config, and those of the other backend: `CodexClient`
    refuses `"allowedTools"`, say. A misspelt key was without effect until now, and has one
    once it is corrected.
  - Keys are strings: `#cleanEnv` is an unknown key. A key that is known can still be nil,
    and then takes its default.

### Added

- `commandPrefix` in `SessionOptions`, for both backends: words to put before the CLI's
  command, to start it with another program such as `podman run`. Without it nothing
  changes.
- `"mcpConfigDir"` in the config of `ClaudeBackend`: the directory in which the file with
  the MCP servers is written, so that it can be mounted in a container. Without it that is
  the temporary directory, as before.
- `"tools"` in the config of `ClaudeBackend`: which of Claude Code's own tools the agent
  has at all (`--tools`). An empty list is none of them. The tools of MCP servers are not
  affected. `startSession` fails with the kind `invalid_option` if it isn't a list of
  names. Without it nothing changes.
- `"askPermission"` in the config of `ClaudeBackend`: what `"allowedTools"`,
  `"disallowedTools"` and the mode leave open is no longer denied but handed to you as a
  `permission_request` event. Answer with `allowPermission:` or `denyPermission:message:`,
  now or later, while the session goes on streaming. `openPermissionRequests` and
  `permissionWaitMs` say what is open, and for how long questions were. It is off by
  default, and then nothing changes.

## 0.2.0

It needs Beamtalk 0.10.0 or later (`min-beamtalk`); 0.9.0 is not supported.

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
- **Breaking:** a start that fails has the kind `not_found` only if there is no such
  program. For a file that can't be executed, or a workspace that isn't there, the kind
  is `cannot_start`. It was `not_found` for all of them.
- **Breaking:** a turn that failed is now answered as an error: a Claude `result`
  with `is_error`, whatever its subtype, and a Codex turn that failed or was
  interrupted, or a JSON-RPC error answer.

### Added

- `SessionOptions`: model, reasoning, system prompt, MCP servers and `env` for one
  session, for both backends.
- `cleanEnv`: the CLI's environment is `env` and nothing else.
- `BackendRegistry`: the backend class for a harness type.
- `SessionResult`, from `sessionResult`: session id, the last message as `text`,
  token usage (`usage`, `usageScope`, and Claude's `sessionUsage` with cached and
  subagent tokens) and the transcript.
- Claude config keys `"settingSources"`, `"strictMcpConfig"` and `"pluginDirs"`,
  to keep a workspace's files from widening what the agent may do.
- An event `permission_denied` for each tool a backend denies.
- `AgentError stderr`: the last lines a CLI wrote when it ended at the start.
- `reason` on `ClaudeError` and `CodexError`: why the CLI could not be started, as a
  Symbol, such as `#not_found`, `#not_executable` or `#bad_directory`; nil for other
  errors.
- `CodexClient` takes `"sandbox"`, `"approvalPolicy"`, `"allowedCommands"` and
  `"allowedMcpTools"` (see the README, "What an agent may do").

### Fixed

- `SessionOptions` and `CodexPolicy` hide their secrets (`env`, `mcpServers`, the allowed
  commands) wherever Beamtalk shows them, also in the state or crash report of another
  actor that holds one. `printString` of a `CodexPolicy` now shows its fields, with
  `[redacted]` for the commands.
- Codex didn't understand the answer with which `CodexClient` approved a request,
  and took it for a refusal (seen with 0.179.0). Approvals now work.
- A request from Codex that `CodexClient` doesn't know, or that came while it waited
  for an answer of its own, was left without an answer. It is now refused or answered.
- `CodexClient startSession` failed every time (`key not found: settings`).
- `ClaudeBackend startSession` timed out unless a `SessionStart` hook was set up.
- `resumeSessionId` resumes a Codex thread; an unknown one is `unknown_session`,
  and no new thread is started in its place. An unknown Claude session is
  `unknown_session` too.
- MCP server settings and `env` are kept out of status, crash reports, logs and
  command lines, and session secrets out of question events and errors.
- A rejected or missing login is said as such, without the key the CLI quotes.
- Output that is not UTF-8, or has a lone surrogate escape, no longer fails or
  hangs a turn.
