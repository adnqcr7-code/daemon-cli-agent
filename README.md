# Daemon

<p align="center"><img src="assets/daemon-mascot.jpg" width="220" alt="DAEMON mascot"></p>

[![M8ven Score](https://m8ven.ai/badge/mcp/adnqcr7-code-daemon-cli-agent-1x875n?v=2150a3625d7b0fd5ae6d622c21735f50)](https://m8ven.ai/mcp/adnqcr7-code-daemon-cli-agent-1x875n?s=readme)

**Linux-first coding agent with a terminal and a native PySide6 desktop.**

This branch is a V1 work in progress. Follow the [Arch install and uninstall guide](docs/desktop-install.md), then run `daemon-desktop /path/to/project` or open DAEMON from the applications menu. Use `daemon` in that folder for the terminal. Close one frontend before resuming its session in the other.

![A real scripted demo edit and verification on Wayland](docs/desktop/chat.png)

With no credentials, the labelled demo can add a docstring to an existing Python function. This writes real files. Use a scratch project and review changes first. Settings can add a catalog profile, including keyless Kilo. For a custom endpoint, use `daemon auth add`. The desktop uses the same credential store and session journal as the CLI.

- **Ctrl K** lists commands. **Ctrl O** opens a folder, **Ctrl N** starts a session, **Ctrl .** stops work, and **Ctrl Z** offers checkpoint restore. Activate a history row to resume it.
- **Ctrl Shift F** opens the Fork playground. The Agents tab runs one read-only reviewer at a time.
- Desktop review accepts or denies the entire tool request. Diff previews can be truncated. Undo applies to the latest new checkpoint in this window. Shell changes may have no checkpoint. The file preview is read-only and limited to 500 KB.
- Set a session budget in Settings or configure `limits.max_session_tokens` and `limits.max_cost_usd`. The guard checks reported totals between calls. Unpriced models and missing usage can leave totals incomplete.
- For scripting, use `printf '%s' 'Explain this project' | daemon run --answer-only -`. Use `--provider demo` to exercise the offline route.

![Real edit permission request](docs/desktop/edit_file.png)

See the [implementation and test log](docs/codex-desktop-v1-notes.md), [CLI smoke](docs/cli-smoke.md), [cross-frontend resume](docs/cross-resume.md) and [Fork measurements](docs/fork-proof.md). The test host ran Debian with virtual displays. The Arch laptop and external HDMI panel still need validation.

![DAEMON fixing a real task in the terminal](assets/daemon-demo.gif)

Real recording: banner, thinking spinner, tool calls, diff, run, verified.

---

## Why Daemon

| Principle | What it means here |
|---|---|
| **Provider independence** | 30+ providers catalogued across 3 protocol adapters (OpenAI-compatible, Anthropic Messages, Gemini). No vendor is hardcoded into the engine. |
| **Intelligent authentication** | Paste a key; Daemon fingerprints it locally, asks at most ONE question when formats genuinely overlap, and verifies against exactly one known endpoint. |
| **Powerful tools, controlled permissions** | 30+ built-in tools behind an allow/ask/deny permission engine with static command analysis, workspace containment and an audit trail. |
| **Reliability over demos** | Every mutating action is checkpointed (`/undo`), tool output is fenced as untrusted data, secrets are redacted everywhere, failures are reported — never hidden. |
| **Separate Research agent** | A deliberately smaller, read-only, citation-driven research agent with its own theme (`Archive`) and its own policy. |
| **First-class MCP** | Real Model Context Protocol client over stdio and Streamable HTTP, with untrusted-by-default server review. |
| **Design references** | `daemon build from <design-url>` reads a documented BITON study (palette, type, spacing, components, flow) and builds to that spec. |
| **Terminal-native** | No web UI, no Electron. Four themes, `NO_COLOR` support, non-interactive mode for scripting and CI. |

## Eval results

`daemon eval` on real bug-fix tasks (fixture tests fail before, pass
after the intended fix). Free models, $0:

| Model | Tasks | Tests pass | Strict pass | Time |
|---|---|---|---|---|
| Kilo `solar-mini-4-5-free` | 5 | **5/5** | 3/5 | 8–240s/task |
| OpenRouter `openrouter/free` | 10 | quota exhausted mid-suite (50 free req/day) | — | — |

Strict pass also requires the exact expected code string and a clean
agent exit; the 2 strict misses were a correct alternative
implementation and an agent that fixed the bug then looped.
Reproduce: `daemon eval --target kilo=upstage/solar-mini-4-5-free`.

## Quick start

Install Daemon, connect a model provider, then run it from the repository you
want to work on. The installers create an isolated environment and print the
exact command to use; you do not need to edit TOML by hand.

### Install the latest release

```bash
pipx install "daemon-agent[keyring,crypto,repl] @ git+https://github.com/adnqcr7-code/daemon-cli-agent"
daemon auth add --provider kilo   # free brain, no key
daemon
```

> PyPI publishing is wired (`.github/workflows/publish.yml`, trusted
> publishing) and pending the one-time PyPI pending-publisher setup.
> Once live, install becomes `pipx install "daemon-agent[keyring,crypto,repl]"`.
> Local Ollama / Ollama Cloud setup: [docs/ollama.md](docs/ollama.md).

For source installs and development, use the platform installers below.

### Windows (recommended)

From a PowerShell window in this repository:

```powershell
.\scripts\install.ps1
```

If PowerShell blocks scripts, run it once with:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\install.ps1
```

The installer creates `.venv`, installs Daemon with secure credential storage
and REPL history, and prints the exact command paths.

### Use another provider

Daemon can identify many API keys automatically:

```powershell
.\.venv\Scripts\daemon.exe auth add
.\.venv\Scripts\daemon.exe auth list
.\.venv\Scripts\daemon.exe models list
.\.venv\Scripts\daemon.exe
```

The key prompt is hidden. Keys are stored in the OS credential manager when
the `keyring` extra is available, otherwise in Daemon's encrypted vault.

### Linux and macOS

```bash
./scripts/install.sh
./.venv/bin/daemon auth add
./.venv/bin/daemon
```

### Run it in any repository

Install Daemon once, then start it from the project directory:

```powershell
cd C:\path\to\your-project
C:\path\to\daemon\.venv\Scripts\daemon.exe
```

Useful one-shot commands:

```powershell
C:\path\to\daemon\.venv\Scripts\daemon.exe run "Fix the failing tests."
C:\path\to\daemon\.venv\Scripts\daemon.exe plan "Add login validation."
C:\path\to\daemon\.venv\Scripts\daemon.exe review
```

## Commands

```
daemon                     interactive engineering agent (the main experience)
daemon init                initialize project state (.daemon/)
daemon run "task"          one-shot, non-interactive (CI/scripting; --json)
daemon eval --target …     run repository task evaluations across models
daemon plan "goal"         create an implementation plan (--execute to run it)
daemon review              reviewer subagent over the current diff
daemon research            the restricted Research agent (REPL or one-shot)
daemon design …            search / show documented BITON design studies
daemon build from <ref>    build an interface from a design reference
daemon auth …              add / list / remove / test / switch / models
daemon models …            list / recommend / set
daemon mcp …               add / list / remove / test / enable / disable
daemon tools               list every registered tool
daemon agents              list specialized subagents
daemon sessions …          list / show / delete / resume
daemon memory …            list / search / clear / add-verified / verified / invalidate
daemon worktree …          create / list / status / remove (per-task git worktrees)
daemon repomap [task]      ranked repo map: most relevant files first
daemon optimize …          list / show / compare per-session optimization reports
daemon config …            get / set / list / path
daemon doctor              diagnose everything (--net to probe endpoints)
daemon version             version, protocols, provider count
```

Inside the session, type `exit`, `quit`, `/exit`, or `/quit` to leave. Ctrl+D
also exits, and Ctrl+C at the input prompt now exits instead of requiring
repeated presses. Other commands include `/plan /build /review /debug
/research /model /models /agents /tools /permissions /diff /undo /compact
/tasks /memory /remember /stats /theme /session /save /resume /clear /mcp
/skills /help`.

## The agents

**Daemon Build** (default) — a senior software engineer. It reads before it
writes, prefers surgical edits, runs the project's tests, and is forbidden
(by prompt *and* by policy) from claiming unverified things work. It can
delegate to specialized subagents: **Architect, Developer, Debugger,
Reviewer, Tester, Security Analyst, Researcher** — read-only roles run in
parallel, mutating roles always run sequentially so two agents never edit
the same files.

**Daemon Research** (`daemon research`) — a separate, lightweight agent for
technical research: web search, page fetching with citations, source
comparison, durable notes. It is restricted *by construction*: its tool
registry physically contains no write/shell/git tools, and its permission
policy denies them even if a future refactor adds them. It uses the
restrained **Archive** theme.

## Token economy

Every tool definition and every old turn is paid for on each request, so
Daemon prunes both before sending — no extra API call, and the agent loop is
unchanged:

- **Context optimizer** — collapses duplicate tool results and, near the
  budget, replaces older turns with a summary (`optimization.context`).
- **Tool pruning** — advertises only the tools the task and this session's
  usage make relevant, always keeping the read/edit/search/shell core
  (`optimization.tools`). A pruned tool still executes if the model calls it.
- **Failure-loop intervention** — when the same call fails three times with
  the same error, the next request carries a short instruction to change
  approach instead of retrying (`optimization.failure_detection`).

Tool pruning and failure-loop intervention follow Microsoft's
TokenEconomizer approach. Reported savings are estimates; provider-reported
usage remains the billing source.

## Architecture

```
daemon/
├── cli.py                 command router (click)
├── context.py             wiring: one place assembles the runtime
├── config.py              layered TOML config (user ← project ← env)
├── providers/             protocol adapters + provider catalog + key detection
│   ├── catalog.py           30+ provider descriptors (pure data)
│   ├── openai_compat.py     Chat Completions (OpenAI, DeepSeek, Groq, …, Azure)
│   ├── anthropic.py         Messages API
│   ├── gemini.py            generateContent API
│   └── detect.py            local key fingerprinting
├── auth/                  vault backends + credential profiles + flows
├── models.py              model registry, capability catalog, recommendations
├── permissions.py         allow/ask/deny engine with command analysis
├── tools/                 filesystem, shell, git, patches, code intel, web
├── agent/                 runtime loop, prompts, sessions, planner, orchestration
├── research.py            the restricted Research agent
├── mcp.py                 MCP client (stdio + Streamable HTTP) and manager
├── project.py             incremental project index
├── memory.py              user/project memory layers
├── checkpoints.py         file-level snapshots powering /undo
├── security.py            redaction, injection scan, path guard
├── ui/                    themes (Obsidian/Archive/Minimal/Classic), renderer, REPL
└── skills.py, plugins.py  skills and the plugin API
```

Adding a provider = one entry in `catalog.py`. Adding a tool = subclass
`Tool` and register it. See `docs/tool-development.md` and
`docs/providers.md`.

## Testing

The automated tests run the real code paths — mock HTTP servers speak the
actual wire protocols (SSE streaming, tool-call chunk reassembly), an MCP
echo server speaks real JSON-RPC over stdio, and the end-to-end suite drives
the installed CLI through auth → detection → model discovery → a real repo
fix → a real pytest run → checkpoint undo. No test requires a paid API key.

```bash
python -m pytest          # unit + integration + security + e2e
```

### Task evaluations

Run the realistic repository-task benchmark against one or more configured
profile/model pairs. The command uses isolated fixture copies and reports task
checks, test results, provider-reported token usage, tool calls, permission
prompts, latency and estimated cost:

```powershell
daemon eval --target anthropic=claude-sonnet-4-5 --target ollama=gemma4:e4b `
  --output eval-results.json
```

Use `--target =MODEL_ID` to use the active credential profile. Evaluation
tasks live in `daemon/evals/tasks.json` (22 real coding tasks — 20 Python,
2 JavaScript — each fixture ships a test that fails before and passes after
the fix); `daemon/evals/v090_tasks.json` and `demo_tasks.json` are
`workflow` suites — scripted smoke tests that do not measure model
intelligence. The suite kind is printed on every run and recorded in the
report. Full guide: [docs/evaluations.md](docs/evaluations.md).

No key yet? Smoke-test the whole path offline first — the scripted demo
provider needs no credentials and no network:

```bash
daemon eval --target demo=demo-scripted --tasks daemon/evals/demo_tasks.json
```

For a real model, store a credential profile once (`daemon auth add` —
paste a key there, never anywhere else; any OpenAI-compatible endpoint
works via `--base-url`), then run the eval above. New configurations require bubblewrap for shell execution.
Run `daemon doctor` to check the effective policy, especially if a prior
user config explicitly disabled sandboxing. See [security](docs/security.md).

Compare the harness against itself and against a bare model on the same
tasks, same model, same prompts — one JSON report with per-config pass
rates, time, cost, rails fired and regressions:

```bash
daemon compare --target anthropic=claude-sonnet-4-5 --report comparison.json
```

`rails-on` is the default run; `rails-off` disables verification and the
sandbox (checkpoints have no off switch in v1.0.0 and still fire);
`bare` is one direct completion with no tools and is expected to score 0
on file-edit tasks — that 0 is the baseline, not a bug. Running the
comparison on Kaggle (Benchmarks Model Proxy): see
[kaggle/README.md](kaggle/README.md).

## Honest limitations

- **LSP availability**: language-server support is opt-in and requires users
  to install and configure their own servers; Daemon does not download them.
- **Provider OAuth**: no provider in the catalog offers OAuth for direct API
  use; MCP HTTP OAuth (authorization code + PKCE) is implemented, with
  PKCE/metadata parsing unit-tested and the live browser flow requiring
  manual verification.
- **Pricing/capability data** in the model catalog is curated and labelled
  approximate; models are discovered live from each provider, and anything
  unknown is reported as unknown — never guessed.
- **Windows PowerShell support** is implemented in the shell tool and
  themes; automated tests execute on Linux, so Windows behaviour is
  best-effort verified (see `docs/installation-windows.md`).

## Documentation

- [Installation](docs/installation.md) · [Windows](docs/installation-windows.md) · [Linux](docs/installation-linux.md) · [macOS](docs/installation-macos.md)
- [Configuration](docs/configuration.md)
- [Task evaluations & head-to-head comparison](docs/evaluations.md) ·
  [Running evals on Kaggle](kaggle/README.md)
- [Providers](docs/providers.md) · [Authentication & key detection](docs/authentication.md)
- [Permissions & security](docs/security.md)
- [Design references](docs/designs.md)
- [MCP integration](docs/mcp.md)
- [Tool development](docs/tool-development.md) · [Agent development](docs/agent-development.md)
- [Troubleshooting](docs/troubleshooting.md)
- [Third-party notices](docs/third-party.md)
- [Contributing](CONTRIBUTING.md) · [Security policy](SECURITY.md) · [Changelog](CHANGELOG.md)

## License

MIT — see [LICENSE](LICENSE). Third-party components: see
[docs/third-party.md](docs/third-party.md).

