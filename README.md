# agents

Agent backends for Beamtalk: `CodexClient`, `ClaudeBackend` and `DuoBackend` subprocess
clients behind the `AgentBackend` seam, with `CodexError`/`ClaudeError`/`DuoError`
taxonomies on a vendored `TaggedError` base. `DuoBackend` (GitLab Duo) [only reads](#duo).

## Requirements

Beamtalk 0.12.0 or later (`min-beamtalk`). Until 0.12.0 is released, use a nightly or edge build,
which counts as 0.12.0: `curl -fsSL https://beamtalk.dev/install.sh | sh -s -- --nightly`.

## Keys of a config

A backend takes only the keys it knows, each with a value of the right type. For anything
else `startSession` fails with an error of kind `invalid_option` that names the key, and
nothing is started. Otherwise a misspelt `"allowedTools"` or `"cleanEnv"` would go
unnoticed, and the agent would have more than you meant.

| Value | Keys of all backends |
|---|---|
| a string | `"command"`, `"resumeSessionId"`, `"model"`, `"reasoning"`, `"systemPrompt"` |
| an integer | `"readTimeoutMs"` |
| true or false | `"cleanEnv"` |
| a dictionary | `"env"`, `"mcpServers"` |
| a list of strings | `"commandPrefix"` |

`DuoBackend` refuses `"reasoning"` and `"mcpServers"`, though.

[What an agent may do](#what-an-agent-may-do) has those of one backend only. The others
refuse them, so don't use one config for all. A known key that is nil counts as left out.
What is inside `"env"` and `"mcpServers"` isn't checked.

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
| `duo` | `HOME`, for a sign-in of `glab` or of `duo` itself. It takes [no other](#duo) |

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

## Words before the command

With `commandPrefix` (`SessionOptions new withCommandPrefix: #("nice", "-n", "10")`, or
`"commandPrefix" => #(...)` in a backend config), another program starts the CLI. The
first word is that program. It gets the other words as arguments, and after them the
command that would have been started without a prefix:

| Backend | What follows the prefix |
|---|---|
| `ClaudeBackend` | `claude --input-format stream-json ...` |
| `CodexClient` | `/bin/bash -lc "codex app-server"`, or with `cleanEnv` `/bin/bash --norc --noprofile -c "codex app-server"` |
| `DuoBackend` | `duo --sandbox true --log-level error acp` |

No shell reads the words. The program has to:

- **pass standard input and output on** without changing or adding anything, and end with
  the CLI's exit code;
- **pass the environment on.** `env` and `cleanEnv` are for the program that is started.
  `podman run`, for example, gives a container only the variables named with `--env NAME`;
- **let the CLI see its files**: the workspace, its login, and for Claude with
  `mcpServers` the file named after `--mcp-config`. That is written at each start, as
  `beamtalk-agents-<uuid>/private.json` in this node's temporary directory, or in the
  directory given as `"mcpConfigDir"`. The words are fixed before the file has its name, so
  give a container that directory, under the same path. Reading it is enough;
- **end what it started when it is ended.** Stopping a session ends the process group of
  the program, and nothing outside it. A container goes on, so end that yourself.

Any user of the machine can read the words in the list of processes, so put no secret in
them. If the program isn't there, the start fails with `not_found`. If it is there but
doesn't find the CLI, it ends, and the start fails with `startup_failed` and its exit
code.

## Pictures with a question

`startTurn:prompt:pictures:title:` sends pictures along with the text. You give the bytes and
their media type; this package opens no files.

```beamtalk
picture := AgentPicture bytes: pngBytes mediaType: "image/png"
backend startTurn: "" prompt: "What is wrong here?" pictures: #(picture) title: "T"
```

With an empty list it is the same as `startTurn:prompt:title:`. With pictures, the text can be
empty.

**`ClaudeBackend`** refuses the following before anything is sent. The error is of kind
`invalid_picture`, its `detail` says which picture and why, no turn starts, and the session
goes on:

| What | Limit |
|---|---|
| type | `image/png`, `image/jpeg`, `image/gif` or `image/webp`, and the first bytes have to be those of that type |
| one picture | 7,500,000 bytes, which are 10 MB in base64 |
| all pictures of a question | 75,000,000 bytes together |
| number | 20 in a question |

`ClaudeBackend problemInPictures: #(picture)` answers the same text, or nil, without a session:
to check a picture as soon as somebody chooses it.

- **Not checked** are width and height, of which the API takes up to 8000 pixels each, and
  whether the rest of the picture is whole. An API that refuses such a picture fails the turn.
- **The limits are those of the Claude API.** Amazon Bedrock takes 5 MB in base64 for a picture,
  which are 3,750,000 bytes.
- **Pictures stay in the conversation**, and count again with each later question.
- **Of an animation** Claude sees the first frame only.
- The bytes are kept out of the log, of `printString` and of crash reports.

**`CodexClient` and `DuoBackend` can't send pictures.** With any, they answer an error of kind `unsupported`,
and nothing is sent. Codex's [documentation](https://learn.chatgpt.com/docs/app-server)
names a web address or the path of a file for a picture, and no way to give its bytes.

The form of the message is from the documentation of Claude's Agent SDK
([Streaming input](https://code.claude.com/docs/en/agent-sdk/streaming-vs-single-mode)), and the
types and limits are from Claude's [Vision](https://platform.claude.com/docs/en/build-with-claude/vision)
page, both read on 2026-12-28. It is tested against a stand-in for the CLI. No picture
was sent to a real Claude.

## A message while the agent works

`steer:` gives the agent a message during its turn. It reads the message between two tool calls
and goes on with both.

```beamtalk
backend canSteer                                   // true while a turn runs, if the CLI can do it
id := (backend steer: "Only the tests, please.") unwrap
backend takeBack: id                               // as long as it is unread
```

`steer:pictures:` sends [pictures](#pictures-with-a-question) with it.

- **When it is read:** as soon as the tool calls that run now have ended. A long command isn't cut
  short. While the agent only writes text, it reads the message after its answer.
- **Events:** `"message_read"` or `"message_taken_back"`, each with the `"message_id"` that `steer:`
  answered. An event comes from a `streamStep`, so go on calling that.
- **The turn ends when nothing is unread.** If Claude Code ends its turn first, it starts another
  one for the message by itself. Here that is one turn: `streamStep` answers its end once, with
  the last result. There are then several `"result"` events, `usage` is their sum, and a
  failure of an earlier part is only in its event.
- **An error of these kinds means that nothing was sent**, so you can send the text in another way:

| Kind | What to do |
|---|---|
| `no_turn` | the turn has ended: send it with `startTurn:prompt:title:` |
| `unsupported` | this CLI, or this backend, can't do it: wait for the end of the turn |
| `not_running` | there is no CLI, or it has ended |
| `invalid_picture` | see [Pictures with a question](#pictures-with-a-question) |

- **A timeout of the call to the actor says nothing.** The message may have been sent, so don't send
  it again. `unreadMessages` tells.
- **After a stop or an exit of the CLI,** `unreadMessages` has the ids of those that were not read.
  They are lost to the agent, also when the session is resumed, so send them again. Remember the texts
  yourself. Two things can happen at a stop:
  - It can still give a `"message_read"` or a `"message_taken_back"`, for what happened just before.
  - It can come in the moment in which the agent begins to read a message, before the CLI has said so.
    That message is then in the list, and in the resumed session, too.
- **After a turn that ended because the agent asked the user something** (`AskUserQuestion`), the CLI
  goes on running and still reads them. Don't send them again unless you stop it first.
- **`takeBack:` returns at once.** Which of the two became of the message is the event. For one that
  was read already it is an error of kind `unknown_message`.
- **It answers no permission question**, whatever it says. A question stays open until you answer it,
  and the message is read after that.
- **A command of Claude Code** (`/compact`) isn't read during a turn, but runs after it.
- **Don't send it from inside the `onEvent` block**, which runs in the backend's own process.

**`CodexClient` can't do this:** `canSteer` is false and `steer:` answers `unsupported`. Codex
documents `turn/steer`, but not how one learns that the message was read.

**`DuoBackend` can't either.** Duo takes no message while a turn runs.

Claude's documentation has [when a message is read](https://code.claude.com/docs/en/agent-sdk/streaming-vs-single-mode)
and that a `result` lists the messages it answers. How the CLI says that it has read one
(`command_lifecycle`) isn't documented, and taking one back is only in the published types of the
Agent SDK (0.3.358). So `steer:` is refused unless the CLI announces the first. `scripts/check_claude_steering.py` checks all of it with the real
CLI (2.1.358) and a stand-in for the model, without an account. Run it after an update of Claude Code.

## What an agent may do

### Claude

These are keys of the `ClaudeBackend` config, not of `SessionOptions`, as they
mean something to Claude only. A key that is left out (or nil) adds no flag,
except `"permissionMode"`, which has a default.

| Key | Flag | What it does |
|---|---|---|
| `"permissionMode"` | `--permission-mode` | the CLI's mode, `"acceptEdits"` by default |
| `"tools"` | `--tools` | which of Claude Code's own tools the agent has at all: a list of names. `#()` is none of them. Left out, it has the CLI's default set |
| `"allowedTools"` | `--allowedTools` | tools (or rules such as `Bash(just test)`) that need no permission. It takes no tool away |
| `"disallowedTools"` | `--disallowedTools` | tools (or rules) that are always refused |
| `"askPermission"` | none | when true, you are asked about a tool that these keys don't settle, see [Answering permission questions](#answering-permission-questions). Left out, it is denied |
| `"settingSources"` | `--setting-sources` | which settings files are read: a list of `"user"`, `"project"` and `"local"`. `#()` reads none of them. Left out, the CLI reads all three |
| `"strictMcpConfig"` | `--strict-mcp-config` | when true, only the servers in `"mcpServers"` are started, and none from `.mcp.json`, `~/.claude.json`, a plugin or claude.ai |
| `"pluginDirs"` | `--plugin-dir`, once for each | a list of plugins to load, each a directory or a `.zip` |
| `"sandbox"` | `--settings` | runs the agent's commands in a sandbox, see [Commands in a sandbox](#commands-in-a-sandbox) |
| `"mcpConfigDir"` | the path in `--mcp-config` | an existing directory in which the file with `"mcpServers"` is written, in a new directory of its own that only the user can open. It is removed as soon as the CLI has started its session. Left out, it is the temporary directory |

What the CLI doesn't decide by itself it asks the backend, which allows what the
mode or `"allowedTools"` allows by name and denies the rest, or with
`"askPermission"` asks you.

#### Which tools an agent has

Three keys sound alike:

- **`"tools"` says what there is.** An own tool of Claude Code that isn't listed doesn't
  exist for the agent, and no rule, mode or answer can allow it. A listed one still needs
  permission.
- **`"allowedTools"` says what needs no permission.** Alone it limits little: the agent
  still has all the other tools, and the mode, or a rule in a settings file, can allow
  them.
- **`"disallowedTools"` says what is refused**, whatever else allows it. A tool that you
  don't name stays, as does one that a later Claude Code adds.

So an agent that can only read, and can use one MCP server:

```beamtalk
#{
  "tools" => #("Read", "Grep", "Glob"),
  "allowedTools" => #("Read", "Grep", "Glob", "mcp__docs"),
  "mcpServers" => #{"docs" => #{"command" => "docs-server"}},
  "settingSources" => #(),
  "strictMcpConfig" => true
}
```

- **The tools of MCP servers aren't affected by `"tools"`**, not even by `#()`. Limit
  those with `"mcpServers"` and `"strictMcpConfig"`, or name them in
  `"disallowedTools"`.
- Give plain names, spelled as Claude Code does (`Read`, not `read`), and no rules such as
  `Bash(just test)`. The CLI ignores a name it doesn't know without saying so. The
  `tools` of its `system`/`init` event are those the agent has.
- `#("default")` is the CLI's default set.
- A value that isn't a list of names, or a name with a comma or white space in it, fails
  `startSession` with the kind `invalid_option`, and nothing is started.

This was checked with Claude Code 2.1.358.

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
allowed can do whatever this node's user can, unless you use `"sandbox"`.

#### Commands in a sandbox

With `"sandbox"` the agent's commands run in Claude Code's own
[sandbox](https://code.claude.com/docs/en/sandboxing), without a question. The system refuses what a
command may not do, so there is no list of commands to keep. Left out, nothing changes.

An agent that reads a repository and runs its tests in a copy:

```beamtalk
backend := ClaudeBackend
  start: workspace
  config: #{
    "disallowedTools" => #("Bash(git *push*)"),
    "sandbox" => #{
      "readOnly" => true,
      "copyDir" => "/srv/copies/task-12",
      "filesystem" => #{"denyRead" => #("/srv/secrets")},
      "network" => #{"allowedDomains" => #("registry.npmjs.org")}
    }
  }
  onEvent: nil
(backend withTimeout: 20000) startSession
```

It needs Claude Code 2.1.345 or later on macOS or Linux, and on Linux `bubblewrap` and `socat`.

| Key | What it says |
|---|---|
| `"readOnly"` | required. `true`: commands can't write in the workspace, and the tools `Write`, `Edit` and `NotebookEdit` are refused. `false`: both can change files there |
| `"copyDir"` | a directory for a copy of the workspace, in which commands may write. See below |
| `"tempDir"` | an existing directory in which the session's own is made, see "Other sessions" below. Choose a short path, and use it for nothing else, as commands can't read anything in it but the session's own |
| `"allowEnv"` | names of environment variables that commands get, besides the basic ones such as `PATH` and `HOME`. They get no others of the CLI's. The CLI's own keys are refused here |
| `"filesystem"` | `"allowRead"`, `"denyRead"`, `"allowWrite"` and `"denyWrite"`, each a list of absolute paths without wildcards. Links are resolved at the start. What is denied stays so inside of a place that is allowed, for `Read`, `Write` and `Edit` too |
| `"network"` | `"allowedDomains"` and `"deniedDomains"`. Without the first, commands reach nothing |

The backend always adds `enabled`, `autoAllowBashIfSandboxed`, `failIfUnavailable`,
`allowUnsandboxedCommands: false`, and for the network `strictAllowlist` and
`allowLocalBinding: false`. A config that says otherwise, or has any other key of Claude's sandbox
(`excludedCommands`, for example), fails `startSession` with `invalid_option`, and so do
`"permissionMode" => "bypassPermissions"`, a `"settingSources"` that isn't empty and
`"strictMcpConfig" => false`. The last two are set for you if you leave them out.

**No work without the sandbox.** `startSession` waits until the CLI says that its sandbox is on, so
its `"threadId"` is known at once and `"confirmed"` is true. If the CLI doesn't say so within
`"readTimeoutMs"`, says no, or is too old, the start fails with the kind `sandbox_unavailable` and
the reason. A session whose CLI takes it back later is stopped with the same error. To ask, the
backend sends the CLI's local command `/cost`. No model is called for it, but a note of it stays in
the conversation. `"readTimeoutMs"`, 5 s by default, covers the start and this answer together: give it
more on a slow machine, and the call to `startSession` more than that.

**What a command can read** is the system, the workspace, the copy and the session's own temporary
directory. The home directory, the CLI's own directory, other sessions' directories and what
`"denyRead"` names are closed. The system is not: name each place outside of the home
directory that holds something secret. That includes the temporary directory of the system (`/tmp`), as far as others have left files open
there. A tool that is installed in the home directory needs `"allowRead"`.

**Other sessions.** Commands and Claude's tools can't read what other sessions of this backend with a
sandbox have, also of those that start later. If `"tempDir"` is left out, their directories are in
`ba-<user id>` in the temporary directory, which only this user can open. If another user has made one
of that name, no session starts: give a `"tempDir"` then. A session *without* a sandbox
that has `"mcpServers"` writes their keys to the temporary directory of the system, or to its
`"mcpConfigDir"`. So if there are such sessions too, give them an `"mcpConfigDir"` of their own, and
give the same one to the sessions with a sandbox. Without it a command that runs already can read
the keys of a session that starts, and on Linux a command can fail with `bwrap: Can't mkdir`.

**The temporary directory** of a session is its own. `TMPDIR` names it, and it is removed at the end.
The backend sets `TMPDIR`, `CLAUDE_CODE_TMPDIR` and `CLAUDE_ENV_FILE`, whatever `"env"` says.

**Programs that a command leaves behind** are ended with the session. On Linux the sandbox does that
at the end of each command. On macOS the backend looks for them, by a mark in their environment, their
parent and their process group. A program that has got rid of all three before it was seen is
missed. It stays in its sandbox.

**A copy for tests.** Your program makes the copy, before the session starts, and removes it. It has
to be there, and may not be in the workspace nor around it. Commands can write there and
nowhere else, and tests that start a local server fail on macOS, as nothing may listen on a port.
Tell the agent where the copy is. What is in it afterwards is the agent's work: run nothing from it
outside of the sandbox, git included, as a `.git` directory can name programs.

**Questions.** Those about Bash are answered with yes, as the command is in the sandbox. What
`"disallowedTools"` names is refused also then. Before the sandbox is confirmed every question is
refused, and with `"askPermission"` you aren't asked. All others go the way they go without a sandbox.

**Directories that don't go together** are refused with `invalid_option`: `"tempDir"` or
`"mcpConfigDir"` in the workspace or the copy, the workspace or the copy with the CLI's own directory in
it (so your home directory can't be a workspace) or the other way round, one place that is both
allowed and denied, and, for an agent that only reads, `"tempDir"` or `"copyDir"` in a directory that the
workspace's file `.git` names. The CLI has to get `HOME`.

**Git.** In a linked worktree or a submodule, Claude Code lets commands write in the `.git` directory of
the main repository, which a commit needs. With `"readOnly" => true` the backend closes it for
writing, and refuses a workspace whose file `.git` isn't as git writes it or names a directory that
isn't there. With `false` a command can move the main repository's branches.

What the sandbox doesn't cover:

- **Claude Code's other tools, MCP servers and hooks** run outside of it. `Read`, `Write` and `Edit`
  are kept to the workspace, the copy and the temporary directory by settings of their own.
- **`"pluginDirs"`** can bring hooks and MCP servers, so give only plugins that you trust.
- **A rule in `"disallowedTools"` is no wall.** A command can be written in many ways. What must not
  happen has to be out of reach: a push fails without a key and without the domain.
- **`"commandPrefix"`:** if it starts the CLI in a container, the workspace, the temporary directory,
  the copy and `"mcpConfigDir"` need the same paths there.
- On Linux the sandbox can leave empty files such as `.mcp.json` in a directory that commands can
  write in, if it is interrupted.

This was tested with Claude Code 2.1.358 on Linux, without an account. On macOS only the settings
were tried, not this backend.

#### Answering permission questions

With `"askPermission" => true` your program decides about the tools that are otherwise
denied because no key allows them:

```beamtalk
backend := ClaudeBackend
  start: workspace
  config: #{"permissionMode" => "default", "askPermission" => true}
  onEvent: [:event | ui note: event]

// Later, from the process that got the answer:
backend allowPermission: requestId
backend denyPermission: requestId message: "Not on this branch."
```

The question is an event with the `"method"` `"permission_request"` and this `"raw"`:

```beamtalk
#{
  "type" => "permission_request",
  "request_id" => "6f1c...",
  "tool_name" => "Bash",
  "tool_use_id" => "toolu_01...",
  "tool_input" => #{"command" => "git push"},
  "reason" => nil
}
```

For a tool of an MCP server it can also have `"read_only"`, see
[Which MCP tools only read](#which-mcp-tools-only-read).

- **`"tool_input"` is not redacted**, as whoever decides has to see it. It can hold
  secrets, so show it but don't log it. This package doesn't log it either. `"reason"` is
  why Claude Code asks, in its words, or nil; it can hold terminal escape codes.
- **What is asked about** depends on the mode: `"default"` asks before a change to a file,
  `"acceptEdits"` doesn't. What `"disallowedTools"` names is refused, and what
  `"allowedTools"` names or `"bypassPermissions"` covers is allowed, without a question.
  `AskUserQuestion` still ends the turn, see
  [Questions for the user](#questions-for-the-user).
- **Go on calling `streamStep`** while a question is open. It answers nil as long as
  nothing comes. Several questions can be open at once; `openPermissionRequests` has their
  ids.
- **Claude Code can take a question back**, when its turn was interrupted, say. Then there
  is an event `"permission_withdrawn"` with the same `"request_id"`, `"tool_name"` and
  `"tool_use_id"`.
- **The end of a turn closes no question**, as a subagent in the background can still wait
  for the answer.
- **Both answers are a `Result`.** It is an error of kind `unknown_request` if the question
  isn't open: it was answered or withdrawn, or the session has ended. A denial also gives
  the event under [Refused tools](#refused-tools).
- **If you limit the time of a turn, take `permissionWaitMs` off.** That is how long at
  least one question was open in this turn, up to now. The package itself sets no limit.
- **Stopping the session drops its questions**, without an event for each.
- **Don't answer from inside the `onEvent` block.** It runs in the backend's own process,
  which would wait for itself. An answer waits for a `streamStep` that is running, up to a
  second.

This follows the published format of Claude's Agent SDK (0.3.358) and is tested against a
stand-in for the CLI, not against a real agent.

#### Which MCP tools only read

A question doesn't say by itself whether a tool changes anything. For the tools of MCP
servers you can ask Claude Code, once the session has started:

```beamtalk
backend askMcpStatus
```

It returns at once. The answer is an event with the `"method"` `"mcp_status"`, from one of the
next `streamStep`s, during a turn or between two. Its `"raw"` is

```beamtalk
#{
  "type" => "mcp_status",
  "servers" => #(
    #{
      "name" => "linear",
      "status" => "connected",
      "tools" => #(
        #{"name" => "get_issue", "read_only" => true},
        #{"name" => "save_issue", "read_only" => false}
      )
    }
  )
}
```

From the call on, each `permission_request` about a tool of an MCP server has the field
`"read_only"` too, by the latest answer.

- **It is the server's own word, and no proof.** `true` means that the server declares the
  tool as reading only (`readOnlyHint` in MCP). Nobody checks that, so ask only about servers
  you trust. Reading can also send something out: a search term, say.
- **A tool that declares nothing counts as one that writes**, and so does one that isn't in the
  latest answer, and every one until there is an answer.
- **This package allows nothing because of it.** You decide.
- **Ask again** when a server has connected since (its `"status"` was `"pending"`, say) or
  its tools may have changed. The statuses are Claude Code's words: `"connected"`, `"failed"`,
  `"needs-auth"`, `"pending"` and `"disabled"`.
- **Nothing else of the answer is passed on**, as it also has the servers' settings, with their
  keys, and error texts.
- **If Claude Code refuses or answers in another form, there is no event**, and every tool
  counts as one that writes. Without a running CLI, `askMcpStatus` answers an error of kind
  `not_running`.
- **`CodexClient` and `DuoBackend` can't do this**: `askMcpStatus` answers an error of kind
  `unsupported`.
  Codex's documentation doesn't say whether it passes on what a server declares, and there
  `"allowedMcpTools"` settles every tool without a question.

This follows `mcpServerStatus()` in the [documentation](https://code.claude.com/docs/en/agent-sdk/typescript)
and the published types of Claude's Agent SDK (0.3.358). It is tested against a stand-in for
the CLI, not against a real agent with real servers.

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

The agent is told what to do instead: to use the search tool for a search, to run one command at a
time instead of a chain, or the listed form of a command that `"allowedTools"` has. For what is
refused on purpose it is told that another form doesn't help.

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

**Changed:** `CodexClient` used to run everything with full access. Now an agent
is confined to its workspace unless you say otherwise. For the old behaviour, set
`"sandbox" => "danger-full-access"`.

These are keys of the `CodexClient` config, not of `SessionOptions`:

| Key | What it does |
|---|---|
| `"sandbox"` | what a command may do without asking: `"workspace-write"` (default), `"read-only"` or `"danger-full-access"` |
| `"approvalPolicy"` | when Codex asks for more: `"on-request"` (default), `"untrusted"` or `"never"` |
| `"allowedCommands"` | the commands that are approved when Codex asks, none by default |
| `"allowedMcpTools"` | the tools of `"mcpServers"` that may be used, none by default: `mcp__<server>__<tool>`, or `mcp__<server>` for all of a server |

A value that isn't known fails `startSession` with the kind `invalid_option`.

#### What each sandbox allows

| | `"read-only"` | `"workspace-write"` | `"danger-full-access"` |
|---|---|---|---|
| read files | all that this node's user can | the same | the same |
| run commands | in the sandbox | in the sandbox | freely |
| write files | nowhere | in the workspace, but not in its `.git` and `.codex` | anywhere |
| network, Unix sockets | no | no | yes |
| listed commands | **outside the sandbox** | **outside the sandbox** | all are approved |
| MCP tools | the listed ones | the listed ones | all |

- **Any command runs in the sandbox without asking**, unless Codex takes it for
  dangerous (`rm -rf`).
- **`/tmp` and `$TMPDIR` aren't writable.** For tools that need a temporary
  directory, set `TMPDIR` in `env` to one in the workspace.
- **Only the workspace's own `.git` is protected**, so the agent can't commit
  there. In a repository in a subdirectory it can, but it can also change the hooks
  and settings that git obeys. Before you list git for either, see
  [Listing git](#listing-git).
- **An agent can still read** the files of this node's user, Codex's login
  included.

#### Approvals

| `"approvalPolicy"` | Codex asks |
|---|---|
| `"on-request"` | when the agent wants a command out of the sandbox, changes files elsewhere or uses an MCP tool |
| `"untrusted"` | before every command and every change to a file. So only the listed commands run, first in the sandbox, and outside it if they fail there |
| `"never"` | not at all: what the sandbox doesn't allow fails, and no list has an effect. With `"danger-full-access"`, Codex refuses `rm -rf` by itself |

An entry of `"allowedCommands"` is made of plain words, such as `just test`. It
matches that command only; ` *` at its end stands for any arguments
(`git commit *`). A request is approved if it is for one such command, run by
`bash`, `sh` or `zsh`, in the workspace itself. Denied are, among others:

- more than one command (`;`, `&&`, `|`, a line break), redirections, variables,
  `$(...)` and wildcards. Quoted text as in `git commit -m 'a message'` is fine;
- the same command in another directory, one in the workspace included.

**A listed command runs with all the rights of this node's user, and so does
whatever it runs.** `just test` runs what the agent wrote in the `Justfile`. List
only what you would let do anything.

Everything else is denied, a kind of request that this package doesn't know
included. The turn goes on, and `onEvent` gets the event described under
[Refused tools](#refused-tools), without the session's secrets. Its `"tool_name"`
is `exec_command` (with `"command"`, `"cwd"` and `"reason"` as its input),
`apply_patch` (Codex doesn't say for which file), `request_permissions`,
`mcp__<server>__<tool>`, or else the name of the request. A command that fails in
the sandbox is no denial and has no such event.

#### Listing git

A listed command runs outside the sandbox, so a listed `git` runs there what the
agent has put where git looks for it. **To list git is to let the agent run any
program outside the sandbox, if it wants to.**

**In the workspace's own repository**, whose `.git` is protected, a second
repository is enough. The agent can create one in the workspace, name a program in
its `core.fsmonitor`, and have it added as a submodule. `git add .`,
`git commit -a`, `git status` and `git diff` then look into it and run the program
(tried with git 2.43 and Codex 0.179.0). `diff.ignoreSubmodules` doesn't prevent
that, as the agent's `.gitmodules` goes before it.

**In a repository in a subdirectory** the agent can also write to `.git` itself.
There, at least turn the hooks off:

```text
git -c core.hooksPath=/dev/null -C clone push *
```

That stops hooks in `.git/hooks` and in a `core.hooksPath` of the repository
(tried with git 2.43). It doesn't stop:

- **Programs named in `.git/config`**: `core.sshCommand`, `credential.helper`,
  `remote.<name>.receivepack` and an `ext::` remote all ran on a push;
  `core.fsmonitor`, `gpg.program` and filters ran on `commit` or `add`. By its
  documentation, newer git can name hooks there as well.
- **Arguments that the final ` *` lets in**: `--receive-pack=<program>` runs a
  program with nothing planted at all.
- **Another destination**: the agent can push elsewhere, with your credentials.

To be safe, don't list git. Clone into a subdirectory, where the agent can commit
in the sandbox without any listed command. Then push from your own code, out of a
clone the agent can't write: `git fetch <the agent's clone> <branch>` there, then
push. With all of the above planted in the agent's clone, neither step ran any of it.

#### What Codex's own files can change

Nothing, unless the sandbox is `"danger-full-access"`:

- **Settings** (`~/.codex/config.toml`) that could widen the rights are overridden:
  writable directories, network, reviewer, web search, `notify`, hooks, plugins, apps
  and MCP servers. Codex uses only the servers in `"mcpServers"`. One that has
  the same name as one of the user's stops the start.
- **The workspace's `.codex`** isn't obeyed, whether the user has marked the
  workspace as trusted or not. Its `AGENTS.md` still is, but not where the user has
  marked it: Codex can only take that back by ignoring both.
- **Rules** (`~/.codex/rules/*.rules`, which Codex also writes when a person
  chooses to always allow a command) can't be overridden. If there are any, the
  session doesn't start, and the error names them. Remove them, or set `CODEX_HOME`
  in `env` to a directory that holds only the login.

If Codex can't be held to the policy, `startSession` fails with the kind
`unsafe_configuration`.

This was checked on Linux with Codex 0.179.0 and a stand-in for the model
(`scripts/check_codex_policy.py`). Not checked:

- a session with a real account, where Codex can offer more tools;
- macOS and Windows. On Windows no listed command is approved, as Codex uses another
  shell there;
- an administrator's files in `/etc/codex`. Their rules, if any, still apply.

### Duo

`DuoBackend` (type `duo`) runs GitLab Duo's CLI, `duo acp`, as an agent that **only reads**: a
reviewer, say. Editing and running commands aren't built, and a config that asks for them
fails with an error that says so. It needs macOS or Linux, and duo 10.11.0 or later.

```beamtalk
backend := DuoBackend start: "/work/project" config: #{"command" => "glab duo cli --yes"} onEvent: nil
```

| Key | Value |
|---|---|
| `"command"` | `"duo"` (default), another path to it, or `"glab duo cli --yes"`. Other arguments are refused |
| `"permission"` | only `"read"`, which is the default |
| `"turnTimeoutMs"` | the time for a turn, 1800000 (30 minutes) by default |
| `"cancelTimeoutMs"` | how long a turn that is out of time has to end, 10000 by default |
| `"stateDir"` | where its files are: `~/.local/state/beamtalk-agents/duo` by default. Keep it out of the project and of the temporary directory |

**What holds it to reading.**

- **Duo's plan mode.** GitLab gives it no tool then that writes files. A GitLab before 19.2 still
  offers one that runs git, `push` included, but Duo asks before it uses that.
- **Every question is refused**, with an event `permission_denied`. What an administrator's
  settings allow without a question isn't asked, though. In the trial with a signed-in Duo it
  asked nothing in the plan mode, so the refusal is only tested against the stand-in.
- **Duo's sandbox** is on. By itself it would still let a command write in the project and in the
  temporary directory.
- It gets no MCP servers and no web search.

Duo confirms the plan mode only for its own process. GitLab hears of it with the first prompt, and
this package can't see which version of GitLab that is.

`startSession` fails with the kind `unsafe_configuration`, before anything goes to the model, if

- Duo is older, or doesn't confirm the plan mode;
- the sandbox isn't there: Windows has none, and Linux needs `bwrap` and `socat`. If they are
  there but don't work, Duo itself refuses to use its tools;
- `~/.gitlab/duo/trusted_commands.json` exists, which lets programs out of the sandbox;
- the project, or a directory above it in its repository, has `.gitlab/duo/mcp.json`.

The last two are looked at again before each turn. A file that comes while a turn begins can
still be missed, so don't change branches under a running session.

With a [`commandPrefix`](#words-before-the-command) the last three look at this machine, and not
into a container, where only Duo itself can refuse. There, see to them yourself. The words of the prefix aren't checked, so they could also give
Duo options or variables that are refused here.

**The sign-in** is the one that is stored on the machine, by `glab auth login` or by `duo`. No
token is taken: only the variables in `DuoEnvironment allowed` reach Duo, and an `"env"`
with any other fails with `invalid_environment`. `HOME` is needed. What the sign-in may do on GitLab, Duo may
do as well, so the rights above are what keeps it from pushing.

**Its settings.** Your own settings, hooks, plugins and MCP servers are left out, by an
`XDG_CONFIG_HOME` of its own for each session. If glab's sign-in is in an `XDG_CONFIG_HOME` of
yours, name its folder with `GLAB_CONFIG_DIR`. Still read are `AGENTS.md`, rules and skills, those
of the project and those in your home directory, and an administrator's settings.
A prompt that begins with `/` isn't taken for one of Duo's commands.

**How a turn ends.** Out of time, it is cancelled, then Duo is stopped (`turn_timeout`). Only a
session whose last turn ended normally can go on or be resumed. For any other the error is
of kind `resume_unsupported`: start a new session, and put what was said before in its
prompt. This is noted in `"stateDir"`, so it also holds after a crash of this node. Of two that resume
the same session, one can go on. After 30 days without a turn it can't go on.

**Tokens.** Duo doesn't say how many it used. `usage` is empty, and not 0, so a limit on
tokens can't hold it. The time for a turn can.

The backend was tested against a stand-in for Duo. `python3 scripts/check_duo.py` checks what it
relies on with your own `duo`, in less than ten minutes: run it before the first use, and after an
update of Duo. It was run once with duo 10.11.0 on a Mac, signed in, and all was as needed: the
plan mode wrote no file, a cancelled turn ended about a second after the cancel, and a new process
remembered the session. It did so after the cancel too, but one try is no reason to resume such a
session, so the backend still refuses that.

## Token usage

`sessionResult` answers a `SessionResult` with two token figures. They cover
different things, so don't add one to the other.

`usage` is `{"input", "output", "total"}`, and `usageScope` says what it covers.
A backend class answers the same as `usageScope` before any session.

| Backend | `usageScope` | `usage` covers | Cached input | Subagents |
|---|---|---|---|---|
| `ClaudeBackend` | `#turn` | the latest turn | left out | left out |
| `CodexClient` | `#session` | the thread so far | part of `input` (not checked) | not checked |
| `DuoBackend` | `#unknown` | nothing: it is an empty dictionary, as Duo doesn't say | - | - |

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
prompt, starts them over. `CodexClient` and
`DuoBackend` leave `sessionUsage` nil.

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

`scripts/check_claude_steering.py` runs the real `claude` to see how it takes a message during a
turn, and needs no account. `scripts/try_claude_steering.py` does the same with yours.

`scripts/check_claude_sandbox.py` shows what Claude Code's own
[sandbox](https://code.claude.com/docs/en/sandboxing) does for an agent that a program starts:
which commands run without a question, what they can write, read and reach, and whether tests run.
It uses your `claude` but not your sign-in, as a stand-in takes the place of the model, so it costs
nothing. It needs Python 3.9, git, and on Linux `bubblewrap` and `socat`, and takes about a minute.
The script's own test needs no `claude`: `python3 test/scripts/test_check_claude_sandbox.py`.
`beamtalk test test/claude_sandbox_integration_test.bt` does the same for the backend's key
[`"sandbox"`](#commands-in-a-sandbox). Run both after an update of Claude Code.

`scripts/check_codex_policy.py` runs the real `codex` against hostile settings
and workspaces, and needs no account. Run it after an update of Codex.

`scripts/check_duo.py` needs a signed-in `duo` ([Duo](#duo)). Its own test doesn't:
`python3 test/scripts/test_check_duo.py`.

## License

Apache-2.0 -- Copyright 2026 James Casey
