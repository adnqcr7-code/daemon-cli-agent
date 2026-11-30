# Evaluations

How to measure DAEMON against real repository tasks, what the numbers
mean, and how to compare the harness against itself and against a bare
model. See also `README.md` (Task evaluations) and
`kaggle/README.md` (running the comparison on Kaggle).

## The suites

| File | Kind | What it measures |
| --- | --- | --- |
| `daemon/evals/tasks.json` | `coding` (22 tasks: 20 Python, 2 JavaScript) | Real model intelligence. Each fixture ships a test that FAILS on the buggy code and PASSES after the intended fix. |
| `daemon/evals/v090_tasks.json` | `workflow` (12 tasks) | Scripted harness behaviour, not model intelligence. |
| `daemon/evals/demo_tasks.json` | `workflow` (1 task) | Smoke test on the scripted demo provider. No key, no network. |

The kind is printed on every run (`Suite kind: coding — …`) and
recorded in the report (`suite_kind`). A `workflow` suite passing
says the harness works; it says nothing about the model.

## Running evals

```bash
# Smoke test — no key, no network, proves the full run end to end:
daemon eval --target demo=demo-scripted --tasks daemon/evals/demo_tasks.json

# Real model — profile first, then the real suite:
daemon auth add                    # paste a key once; never paste it anywhere else
daemon eval --target anthropic=claude-sonnet-4-5 --report eval-results.json
```

`--target` is `PROFILE=MODEL_ID`; use `=MODEL_ID` for the active
profile. The report is one JSON object with per-task pass/fail,
`elapsed_s`, `tokens`, `cost_usd`, `retries`, `rails_fired` and a
per-phase `timing` breakdown. Run the same command against two
profiles to compare two models on identical tasks.

### Plugging in a real provider

Providers are credential profiles, not pasted keys:

```bash
daemon auth add --provider openai        # or anthropic, gemini, deepseek, …
daemon auth list                         # profiles (never the secrets)
daemon auth add --base-url https://my-gateway.internal/v1
```

Any OpenAI-compatible endpoint works via `--base-url` (LiteLLM proxy,
OpenRouter, Ollama, or the Kaggle Model Proxy — see
`kaggle/README.md`). Local models need no key
(`daemon auth add --provider ollama`). Full list:
`docs/providers.md`, `docs/authentication.md`.

## Sandbox: off by default

The shell tool runs **unsandboxed by default** (`sandbox.shell =
false`). That is the documented behaviour, not a gap: sandboxing is
opt-in until it has survived real use. Turn it on in config:

```toml
# ~/.daemon/config.toml (or <workspace>/.daemon/config.toml)
[sandbox]
shell = true
```

With it on, shell commands run inside bubblewrap (see
`docs/security.md` — "Shell sandbox"). If sandboxing was requested
but no backend is available, a run **fails closed** instead of
silently running unsandboxed. Two explicit escapes, for runs where
you accept the risk or do not need a shell at all:

```bash
daemon run --allow-unsandboxed-shell "<task>"   # or DAEMON_ALLOW_UNSANDBOXED=1
daemon run --no-shell "<task>"                  # shell tool removed entirely
```

`daemon doctor` reports the shell policy (22 checks, including
"shell tool" and "command classifier"). The same flags exist on
`daemon demo`.

## Head-to-head comparison (`daemon compare`)

`daemon compare` runs the SAME task set, SAME model, SAME prompts and
timeouts under three configs and emits ONE comparison JSON:

```bash
daemon compare --target anthropic=claude-sonnet-4-5 --report comparison.json
# or: python -m daemon.compare --target PROFILE=MODEL --tasks ... --report ...
```

| Config | What it is | What is disabled |
| --- | --- | --- |
| `rails-on` | The default `daemon run` | Nothing. Verification on, checkpoints on, sandbox as configured (off by default), no worktree. |
| `rails-off` | The same run, minimal | `verification.enabled = false` and `sandbox.shell = false`, via a project config baked into throwaway fixture copies. Checkpoints are NOT disabled — v1.0.0 has no flag or config key for them, so they still fire; the report says so. Permission gates stay on. |
| `bare` | One direct provider completion per task | Everything: no tools, no repo context, no file edits. Scored with the same file checks on an untouched fixture copy. |

The report holds, per config: pass rate, total time, total cost,
rails-fired counts; plus `regressions` — tasks passing in one config
but failing in another.

**Read `bare` honestly.** It is expected to score **0 on file-edit
tasks**: the fixtures ship failing code and the bare model never
touches a file. That 0 is the baseline for what the raw model alone
contributes, not a failure of the comparison. The report also records
`answer_mentions_expected` (whether the bare reply text contains each
expected snippet) as a diagnostic — never a pass. The bare output is
never applied to the workspace to make it look better; if anyone
wants that variant, it must be a separate, labelled config. See
`daemon/compare.py` for the full design note.

`--configs rails-on,rails-off,bare` selects a subset (default: all
three). `--tasks` picks another task file. The two daemon configs
reuse `daemon.evaluation.run_evaluations`; the comparison only
prepares per-config derived task files.

## Running the comparison on Kaggle

Primary route is Kaggle Benchmarks (Model Proxy, AI $ quota) —
`kaggle/README.md` has the exact commands, the quota numbers and the
cost guard (3-task default, `max_completion_tokens=2048`). The
secondary CPU-notebook script (`kaggle/run_on_kaggle_cpu.py`) runs
the same comparison with your own key. Neither route was executed
live while writing this — no Kaggle credentials were available — and
both READMEs say so.
