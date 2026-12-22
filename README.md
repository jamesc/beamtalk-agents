# agents

Agent backends for Beamtalk: `CodexClient` and `ClaudeBackend` subprocess
clients behind the `AgentBackend` seam, with `CodexError`/`ClaudeError`
taxonomies on a vendored `TaggedError` base.

## Requirements

Beamtalk 0.10.0 or later, for `Subprocess open:args:cleanEnv:dir:`. The first
build that has it is the nightly of 2026-12-22 (c091257).

## A clean environment

By default a CLI inherits this node's environment, with the session's `env`
added. With `cleanEnv` (`SessionOptions new withCleanEnv: true`, or
`"cleanEnv" => true` in a backend config), `env` is the CLI's **whole**
environment. Nothing is added, so pass what the CLI needs.

`PATH` is required: without it the start fails with an error of kind
`invalid_environment` and nothing is run.

| Variable | For |
|---|---|
| `PATH` | the CLI and the tools it runs (required) |
| `HOME` | the login and settings of both CLIs, by default |
| `LANG`, `TMPDIR`, `USER`, `SHELL`, `TERM` | as your tools need them |
| `SystemRoot`, `USERPROFILE`, `APPDATA`, `LOCALAPPDATA`, `TEMP`, `PATHEXT`, `ComSpec` | Windows |
| `HTTPS_PROXY`, `NO_PROXY`, `NODE_EXTRA_CA_CERTS` and the like | if this node reaches the API through a proxy |

To find its login, each CLI needs one of:

| CLI | Login |
|---|---|
| `claude` | `HOME` (`USERPROFILE` on Windows), or `CLAUDE_CONFIG_DIR`, for a `claude login`; else `CLAUDE_CODE_OAUTH_TOKEN`, `ANTHROPIC_API_KEY` or `ANTHROPIC_AUTH_TOKEN` |
| `codex` | `HOME` (for `~/.codex`) or `CODEX_HOME`, holding a `codex login` |

For `codex`, `OPENAI_API_KEY` or `CODEX_API_KEY` alone did not sign the
app-server in (0.179.0); run `codex login --with-api-key` with the same `HOME`
or `CODEX_HOME` first. On macOS `claude` keeps its login in the Keychain, so
pass `USER` as well (not checked here). Other providers (Bedrock, Vertex, a
gateway) need their own variables.

`cleanEnv` governs what the CLI is started with. The CLI is not started through
a login shell, but it still reads its own files under `HOME` (settings, and
possibly shell profiles for the commands it runs; not checked here). Where that
matters, give it a `HOME` that holds only the login.

With `cleanEnv`, the values in `env` are still removed from error texts, except
those of the variables in the first table other than the proxy row: paths, locale
and the like (`CliProcess basicVariables` has the list). A proxy URL can hold a
password, so it is removed.

## What an agent may do

### Claude

These are keys of the `ClaudeBackend` config, not of `SessionOptions`, as they
mean something to Claude only. A key that is left out (or nil) adds no flag,
except `"permissionMode"`, which has a default.

| Key | Flag | What it does |
|---|---|---|
| `"permissionMode"` | `--permission-mode` | the CLI's mode, `"acceptEdits"` by default |
| `"allowedTools"` | `--allowedTools` | tools (or rules such as `Bash(just test)`) that need no permission |
| `"disallowedTools"` | `--disallowedTools` | tools that are always refused |
| `"settingSources"` | `--setting-sources` | which settings files are read: a list of `"user"`, `"project"` and `"local"`. `#()` reads none of them. Left out, the CLI reads all three |
| `"strictMcpConfig"` | `--strict-mcp-config` | when true, only the servers in `"mcpServers"` are started, and none from `.mcp.json`, `~/.claude.json`, a plugin or claude.ai |
| `"pluginDirs"` | `--plugin-dir`, once for each | a list of plugins to load, each a directory or a `.zip` |

What the CLI doesn't decide by itself it asks the backend, which allows what the
mode or `"allowedTools"` allows by name and denies the rest.

#### What a workspace can change

**Without isolation, the files in a workspace can widen the agent's rights.** By
default the CLI also obeys the following, whatever `"allowedTools"` says and
without asking the backend:

- allow rules in `.claude/settings.json` and `.claude/settings.local.json`, in
  the workspace or in the git repository around it. Git need not track them;
- hooks in those files: they run commands, and a `PreToolUse` hook can approve
  any tool;
- `.mcp.json`, whose servers are started;
- the user's own `~/.claude/settings.json` and `~/.claude.json`.

Anyone who can write to the workspace can add such a file: the repository that was
cloned, or a command an earlier session ran. To shut all of these out:

```beamtalk
ClaudeBackend
  start: workspace
  config: #{
    "settingSources" => #(),
    "strictMcpConfig" => true,
    "pluginDirs" => #("/opt/my-plugins/reviewer")
  }
  onEvent: nil
```

- `"mcpServers"` still work. Skills in `.claude/skills` and the instructions in
  `CLAUDE.md` are no longer read; pass skills in a plugin, where they are named
  `plugin:skill`.
- A plugin can hold hooks, so keep its directory where the agent can't write. A
  relative path is taken from the workspace. A path that doesn't exist doesn't
  stop the CLI: the session goes on without the plugin, and `plugin_errors` in
  the CLI's `system`/`init` event says so.
- According to Claude's documentation (not checked here), policy that an
  administrator set on the machine still applies, and Claude's memory of the
  project is still read (`CLAUDE_CODE_DISABLE_AUTO_MEMORY=1` in `env` turns that
  off).

The rest was checked with Claude Code 2.1.356, but for claude.ai's servers.
Isolation limits what the *files* can allow. It is no sandbox: a command that is
allowed can do whatever this node's user can.

#### Refused tools

`onEvent` gets an event for each tool the backend denies. Its `"method"` is
`"permission_denied"`, and its `"raw"` is

```beamtalk
#{
  "type" => "permission_denied",
  "tool_name" => "Bash",
  "tool_use_id" => "toolu_01...",
  "tool_input" => #{"command" => "git push"}
}
```

A tool that the CLI refuses without asking (`"disallowedTools"`, mode
`"dontAsk"`) isn't in these events. The CLI reports most of them in a `system`
message of subtype `permission_denied`, without the input. The full list for a
turn, of both kinds, is `permission_denials` in the CLI's `result` message: in
its event, in the `"message"` of the turn's result, and in the `message` of the
error if the turn failed. Entries have the same three fields as above.

The session's secrets are replaced with `[redacted]` in the event and in
`permission_denials`, the same ones as in error texts. A secret the session
doesn't know of stays, and other events are passed on as the CLI wrote them.

#### Questions for the user

A turn in which the agent asks the user something ends with an error of kind
`turn_input_required`. Both backends remove the session's secrets from the
request, in its event and in the error's `message`, and from the `message` of a
failed or cancelled turn's error. Other events that quote the question (the
`assistant` message that calls `AskUserQuestion`, say) are not changed.

### Codex

`CodexClient` has no such limits. It always asks for the sandbox policy
`dangerFullAccess` and approves everything the app-server asks for, so **a Codex
agent can do whatever this node's user can**, and no config key changes that.

## Token usage

`sessionResult` answers a `SessionResult` with two token figures. They cover
different things, so don't add one to the other.

`usage` is `{"input", "output", "total"}`, and `usageScope` says what it covers.
A backend class answers the same as `usageScope` before any session.

| Backend | `usageScope` | `usage` covers | Cached input | Subagents |
|---|---|---|---|---|
| `ClaudeBackend` | `#turn` | the latest turn | left out | left out |
| `CodexClient` | `#session` | the thread so far | part of `input` (not checked) | not checked |

For Claude `total` is `input` plus `output`. For Codex all three are the
app-server's `tokenUsage.total`.

`sessionUsage` is what the session has used so far, subagents and cached input
included: `{"input", "output", "cacheRead", "cacheCreation", "total"}`.

- `input`: input that was neither read from nor written to the cache.
- `output`: output.
- `cacheRead`: input read from the cache.
- `cacheCreation`: input written to the cache.
- `total`: the sum of the four.

`ClaudeBackend` takes it from the `modelUsage` of each `result`, summed over the
models. Each is a running total: use the latest, and don't sum them over turns.
It is nil until a `result` has reported tokens. A resumed session counts the
earlier turns too, if Claude Code is 2.1.277 or later and the earlier process
exited normally; otherwise the totals start at zero. `/clear`, sent as a
prompt, starts them over. `CodexClient` leaves `sessionUsage` nil.

The `"usage"` of an `onEvent` event is what that one message reports, and is not
either of these figures. It is nil for a message that reports none, and for a
subagent's progress (`task_notification` and the like), which has a total but no
input or output counts.

## Building

```bash
just build
```

## Testing

```bash
just test
```

Unit tests run everywhere. Integration tests need the real CLIs and skip
without them: `codex` for `CodexClientIntegrationTest`, `claude` for
`ClaudeBackendIntegrationTest` (its `testStartTurn` also needs
`ANTHROPIC_API_KEY`).
