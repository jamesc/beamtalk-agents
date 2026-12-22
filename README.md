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
