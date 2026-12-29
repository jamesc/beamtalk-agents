# Trial: an agent over ACP, with GitLab Duo's `duo acp` (BT-7394, step 1)

Nothing here is part of the `agents` package, and this isn't meant to be merged.

**In short.** The protocol is not the problem: a client is about 250 lines, and Duo's side of it is
complete. The sign-in is. With your own sign-in, Duo is **not good enough for a worker that writes**. With an
account of its own that has few rights, and Duo's sandbox on, it probably is. [`duo_trial.py`](duo_trial.py) has
been tried once with a signed-in Duo on a Mac; [what it showed](#what-the-signed-in-run-showed) is below.

How far each statement goes:

- **code**: read in the source, not seen happening. Duo's client is `gitlab-lsp` v10.11.0; GitLab's
  server side is `ai-assist` at `c0e4c0aa` (2026-12-24). Your instance may run another version.
- **tried**: seen here, with duo 10.11.0 **without a sign-in** (handshake and refused session only), the
  example agent of the protocol's TypeScript SDK 2.16.1, or our stub.
- **open**: only a signed-in run can show it.

These marks are from before the signed-in run. Where the two differ, the run counts.

## What the signed-in run showed

One run, with duo 10.11.0. All nine parts have run.

| Part | Result |
|---|---|
| 1. What asks | A command always, with its exact text in `rawInput`. Reading and creating files never. After refusals it went on with the next step |
| 2. A refusal without advice | `end_turn` after one tool call. It tried no other way |
| 3. A command without the sandbox | Reads Duo's storage, can use the stored sign-in, has the network, and writes in the home directory |
| 4, 5. Cancel | With an open question at once; with a running command after 2.3 s, and the command was gone |
| 6. `session/load` | Sends the past again |
| 7. `session/resume` | Sends nothing, but **the prompt after it failed**: the command cancelled in part 5 was asked about again, and then came error -32603 |
| 8. Plan mode | No question, no file written |
| 9. A command in the sandbox | Can do none of the four |
| Usage | How full the context is, and nothing else |

**So: don't resume a session whose last turn was cancelled or crashed.** The client keeps "cancelled" only in memory. A
new process finds the old question still open in the stored conversation, and asks it before it sends the prompt; but the
server has stopped that session (code). Start a new session, with the history as text.

**Where 10.5.0 comes from.** Not from npm: `@gitlab/duo-cli` stopped at 9.16.0. Since 10 it is a program of
its own in the package registry of GitLab's public `gitlab-lsp` project, fetched by GitLab's install script or
by `glab duo cli --install`. 10.5.0 is of 2026-11-24, the latest is 10.11.0 of 2026-12-18. `duo acp` is still
marked experimental. **glab's copy can do it too**: it comes from the same registry package, glab passes its arguments
on (code, glab 1.141.0), and `glab duo cli --yes acp` answered the handshake with the 10.11.0 binary (tried).

## The six questions

### 1. Does it ask before every tool that writes, runs or uses the network? No.

GitLab's server decides, from what the client says is approved in advance (code):

| | Normal mode ("build") | Plan mode |
|---|---|---|
| Read files and git history; read from GitLab | never asks | never asks |
| **Create and edit files** | **never asks** | not offered |
| Run a command (which is also the only way to use git) | asks | not offered |
| Write to GitLab (merge request, issue, comment, commit) | asks | not offered |
| MCP tools | ask, unless a settings file approves them | ask |
| Web search, if switched on for the account | never asks | never asks |

- There are two agents, and the instance picks one. The older ("chat") also has `start_flow`, which starts an
  agent on GitLab's side. The client doesn't approve it in advance, but comments in both programs say that
  GitLab does. Whether it asks: open.
- A settings file of the person or the administrator can take questions away. An administrator's rules on
  GitLab can add or remove them. `GITLAB_DANGEROUSLY_SKIP_PERMISSIONS` takes all of them away.
- **What a question carries** (code): for a command the exact text in `rawInput.command`, for a file the path and a
  diff. That is enough for a rule. But a command is one shell string, so `git add x && git push` starts like
  `git add *`. We have to take it apart ourselves; [`AcpRule`](src/acp_rule.bt) refuses anything with
  shell syntax. Other tools have no field with their name, only a title for people.

### 2. After a refusal?

It goes on in the same turn (code). What the model is told differs: the newer agent is told to "consider
alternative approaches or ask the user", the older one to stop. So the newer one may well try another way, and
writing files is a way that isn't asked about. What it really does: open.

### 3. Continue and stop

Both are there: `session/load` (sends the past again) and `session/resume` (doesn't) are announced
(tried), and work from a new process because the session is kept **on GitLab**, not on the computer (code).
`session/cancel` ends the turn with `cancelled` and kills the running command (code). Our client does all
of it against the stub, and cancels the SDK's example agent (tried).

### 4. Model, usage, to-do list, end

- **Usage: no number for a budget.** Only `usage_update {used, size}`, which is how full the context is. No tokens
  of a turn, no split, no credits (code). Willow would show `at least`, and only a time limit would hold.
- Model: listed and settable per session, but setting it changes the person's own choice for good (code). Use
  `GITLAB_DUO_MODEL` instead.
- To-do list: yes, as `plan`. End: `stopReason`. Failure: an error with a text, and -32000 when not signed
  in (tried). Warnings come as ordinary answer text that begins with "Warning: " (code).

### 5. What it reads by itself

`AGENTS.md` (the project's and the person's), chat rules, skills, commands, plugins, `mcp.json`, hooks and settings,
from the project and from `~/.gitlab/duo` and `~/.agents` (code). There is no switch like Claude Code's
`--setting-sources=`. The person's part can be left out with a `HOME` of its own; then the sign-in has to come in
through the environment. The project's part can't be left out. A project's MCP servers and hooks don't start unless
approved; the person's do. A configured server with the same name wins over one we pass.

### 6. The sign-in

Plainly: **Duo needs a sign-in to think at all, so a sign-in is always where the agent is.** Willow's rule that
an agent gets no forge token can't hold here. A token with the scope `api` can do whatever its account can: push,
approve, merge, change settings.

By the code, these are the ways to it:

- A `GITLAB_TOKEN` in the environment **is passed on to every command the agent runs**.
- A sign-in through `glab`, or stored by Duo, is a file or keychain entry that a command of the same user can use.
- Duo's own GitLab tools use it without any command. There only the question stands in between.

Refusing `git push` is not enough. The agent writes files without asking, so as soon as *one* command is allowed
that runs them (`just test`), it can run anything, with the sign-in in reach.

| What would keep it from pushing and merging | How far it goes |
|---|---|
| Refuse every GitLab write and every command not on a list | Falls with the first allowed command that runs project code |
| Pass the token as `GITLAB_OAUTH_TOKEN` | Duo removes that name from commands (code). A file or another process may still show it |
| Duo's sandbox (`DUO_SANDBOX_ENABLED=true`; macOS, and Linux with bubblewrap) | Commands get no tokens and reach only GitLab; many secrets can't be read. Off by default. MCP servers' tools and hooks stay outside |
| **An account of its own**: Developer in the one project, protected `main` that it can neither push nor merge to | **Holds on GitLab's side, whatever happens here.** It can still push other branches, open merge requests and read what it is a member of |

**Good enough for a worker that writes?** With your sign-in: no, at no level that writes or runs commands. With its
own account and the sandbox, and every GitLab write refused: probably yes, as the run showed that the sandbox holds for commands. For reading and
planning, plan mode is enough: it wrote nothing in the run. Commands stay refused.

## Recommendation

1. Try the GitLab way with the existing agents first, as the issue says. Nothing here speaks for hurrying.
2. The script below has run, and confirms what step 3 needs.
3. Build the backend small: `read` as plan mode with every command refused; writing only
   with an account of its own and the sandbox, and refused otherwise. `commands` needs our own matching. Say that
   there is no token budget.
4. Don't expect the next ACP agent for free. The protocol part can be shared. Which tools ask, what is read by
   itself and where the sign-in goes is Duo's own, and needs a trial like this one for each agent. That is what ADR 0169
   says against ACP, and it held.

## Still open

- Whether `start_flow` asks. The script doesn't try it.
- Whether a command can reach a token that is passed as `GITLAB_OAUTH_TOKEN` (part 10, which needs `GITLAB_TOKEN`).
- Not covered by the script: leaving out the person's settings with a `HOME` of its own, MCP tools, an account with few rights.

## To run it (a Mac, once, under ten minutes)

1. You need Duo 10.5.0 or later: a `duo` of its own, or the one of `glab duo cli` (`glab duo cli --install`, then
   `glab duo cli update`). See [GitLab's instructions](https://docs.gitlab.com/user/gitlab_duo_cli/). The npm package is
   too old. The script looks for both, prints their versions and takes the newer; `--duo PATH` names another.
2. Sign in as you usually do for `duo`, in your own terminal. **Never paste a token** into the script, a chat or an
   issue; the script has no place for one. glab's copy uses `glab auth login` or the environment, not a sign-in
   that `duo` itself has stored; if that is what you have, add `--duo "$(command -v duo)"`.
3. Get the script and run it:
   ```bash
   git clone --branch claude/bt-7394-acp-trial https://github.com/jamesc/beamtalk-agents.git acp-trial
   python3 acp-trial/trial/acp/duo_trial.py
   ```
   If your GitLab isn't gitlab.com, set `GITLAB_URL` as you do for `duo`.
4. It says what it will do and waits for `yes`. If it stops with "namespace", choose a default namespace in `duo`, or
   add `--remote <address of a project>`; pushing to it is turned off in the throwaway repository.
5. Read `log.txt` before you pass it on. Tokens, names, addresses and hosts are masked and the agent's answers aren't
   in it, but masking can miss something. Lines marked "(not in the log)" are only on your screen: leave them out.
   Don't put the log into a repository or an issue.

**Undo**: `rm -rf` the directory that the last line names, and `acp-trial`. The sessions stay in your list of Duo
sessions on GitLab. If you installed `duo` only for this: `rm ~/.local/bin/duo ~/.local/state/gitlab/storage.json`,
and take out the `PATH` line if the installer added one to your shell's file. If glab fetched it: delete the file that
`glab config get duo_cli_binary_path` names. The script doesn't change your settings
or your choice of model.

## What is here

| | |
|---|---|
| `duo_trial.py`, `test_duo_trial.py` | The script for the signed-in run, and its test against the stub |
| `src/`, `test/` | The throwaway client in Beamtalk: start, session, a turn in steps, questions by a rule, cancel, continue |
| `stub_agent.py` | Stands in for `duo acp`, in the shape its code gives the messages. It shows that our side works, not what Duo does |

`beamtalk test` and `python3 test_duo_trial.py` in this directory run both tests. CI doesn't.
