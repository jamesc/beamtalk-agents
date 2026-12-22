# agents

Agent backends for Beamtalk: `CodexClient` and `ClaudeBackend` subprocess
clients behind the `AgentBackend` seam, with `CodexError`/`ClaudeError`
taxonomies on a vendored `TaggedError` base.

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
