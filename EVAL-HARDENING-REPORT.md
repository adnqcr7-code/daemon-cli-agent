# DAEMON eval-hardening — final report

Branch: `eval-hardening`, from v1.0.0 (`5ecd0bb`). **Nothing pushed, no
release created, no money spent, no API key used.** All live-model
verification is documented as requiring a key; everything run here used
the scripted demo provider or mocks only.

Work order: fix findings from three independent evals (Meta Muse, OpenAI
ChatGPT, Manus) so DAEMON can be benchmarked credibly on Kaggle with a
real model. Hardening + evidence only — no feature expansion, no change
to provider-adapter architecture or agent workflow design.

## Status per item

| Item | Status |
| --- | --- |
| P0-1 Sandbox explicit + fail-safe | DONE, verified live by coordinator |
| P0-2 Real coding suite ≥20 + `daemon eval --report` | DONE, verified live by coordinator |
| P0-3 Overhead attribution (measure, then lazy) | DONE, verified live by coordinator |
| P0-4 Docs consistency to v1.0.0 | DONE, verified by grep |
| P1 Head-to-head + Kaggle | DONE (mock/dry-run only — Kaggle NOT run live, see below) |
| Definition of done 1–7 | All met except live-model runs (blocked: no key) |

## P0-1 — Sandbox explicit + fail-safe

New central helper `resolve_shell_policy()` in `daemon/sandbox.py`
(frozen `ShellPolicy`: backend name/availability, sandbox level,
`shell_enabled`, reason, warning). It reads `DAEMON_ALLOW_UNSANDBOXED`
here and nowhere else (`1/true/yes/on`). Detection via probed
`select_backend()` + `sandbox_status()`; a backend counts only when
selection actually returns one.

- `daemon run` / `demo` gained `--allow-unsandboxed-shell` and
  `--no-shell` (mutually exclusive, threaded through plan helpers too).
- `build_context()` resolves the policy once (shared startup path for
  run/demo/plan/REPL), attaches it as `ctx.shell_policy` /
  `config.shell_policy`, emits the one-line stderr warning, and
  unregisters `run_command` when disabled. `RunCommandTool.run()`
  raises `ToolError` with an actionable message when disabled.
- The exact stderr line: `WARNING: sandboxing unavailable — shell
  execution will run unsandboxed; pass --allow-unsandboxed-shell or set
  DAEMON_ALLOW_UNSANDBOXED=1 to proceed, or --no-shell to disable the
  shell tool.`
- `daemon doctor` now reports **22 checks** (was 20): new rows `shell
  tool` (ok/warn/info with reason) and `command classifier`
  (`static-rule (deny/ask/allow/unknown) — unknown commands are treated
  as ask (fail closed)`). Live on this host: **22 checks, 13 ok,
  4 warnings, 0 failures**; `shell tool — enabled - sandboxed via
  bwrap (filesystem isolation)`.

**Deliberate scoping decision (recorded, not hidden):** fail-closed
triggers only when `sandbox.shell` was requested. With the default
(sandbox off), the shell keeps its documented unsandboxed behaviour
with no warning — failing closed on the default would have disabled
the shell for every existing run/demo/eval. The work order's wording
("if no backend, require opt-in") is satisfied for the case it names
— a sandbox that was requested but is unavailable.

**Caveat:** `plan_for()` keeps its legacy warn-and-run fallback for
direct callers, so `verify.py` / codeintel tools that call `run_shell`
directly (not via `run_command`) are **not** fail-closed by this
change — only the agent shell tool and the `build_context` startup
path are. Hardening those paths would need `runtime.py`/`verify.py`
changes; flagged for a follow-up, not silently skipped.

Tests: new `tests/test_sandbox_failsafe.py`, **15/15 pass** — both
paths (no backend + no opt-in → disabled/refusal; flag or env opt-in
→ runs unsandboxed with warning once), `--no-shell` with a backend
present, doctor rows, default-off still runs. Verified live by the
coordinator on all three policy paths (helper-level, monkeypatched
no-backend; host install untouched).

## P0-2 — Benchmark quality: real coding tasks + `--report`

- `daemon/evals/tasks.json`: **2 → 22 real tasks**, top-level
  `{"kind": "coding", ...}`, every task `"kind": "coding"`. Coverage:
  multi-file (`multi-file-rename-helper`), refactor
  (`refactor-duplicate-tax`), read-code bugs (`fix-off-by-one-page`,
  `cache-ttl-expiry`, `deep-merge-dicts`), test-writing
  (`write-regression-test-divide`), ambiguous spec with stated
  assumption (`ambiguous-round-half-up`, half-up stated in prompt and
  code comment), plus dedupe, CSV quoting, retry, email TLD, slugify,
  rate-limit, JSON datetime, search, queue, leap-year, clamp.
  Languages: 20 Python + **2 JavaScript** (`js-fix-array-sum`,
  `js-parse-query-repeated`, `node --test`). Go/Rust/Java/Ruby
  explicitly excluded — `go`, `cargo`, `javac`, `ruby` are all absent
  on this host; only `node` v24.22.1 is present. Not faked.
- Scripted suites relabelled, not weakened: all 12 tasks in
  `daemon/evals/v090_tasks.json` and the 1 task in
  `daemon/evals/demo_tasks.json` got `"kind": "workflow"` + top-level
  metadata `Workflow/smoke tests (scripted provider — does not measure
  model intelligence)`. `daemon eval` prints that label to stderr so
  stdout stays parseable JSON.
- `daemon eval --report PATH` added; `--output` kept as an alias
  (different paths → clear `UsageError`, exit 2). Report JSON per
  task: pass/fail, `elapsed_s`, `tokens` (null when the payload has
  no usage), `cost_usd`, `retries` (0 when absent), `rails_fired`
  `{checkpoint, verification, subagent}`, and `timing`
  `{setup_s, provider_s, tool_s, verification_s, checkpoint_s,
  total_s}`. `verification_s` is measured around the evaluator's own
  verify command; the other phases are null unless the runtime
  reports them (P0-3 now does — see below). Top-level `suite_kind` /
  `suite_note`; existing `summary` shape unchanged.

Fixture verification: scripted check for **all 22/22 — FAIL before the
intended fix, PASS after** (scratch copies, discarded). Coordinator
spot-checked two independently: `write-regression-test-divide` (fails
before, 2 passed after) and `js-fix-array-sum` (fails before, passes
after). One fix during verification: `js-fix-array-sum`'s
`files_contain` substring was wrong and was corrected + re-verified.

Live demo (coordinator, demo provider): `daemon eval --target
demo=demo-scripted --tasks daemon/evals/demo_tasks.json --report
/tmp/eval-report-demo.json` → stderr `Suite kind: workflow — …`,
1/1 passed, report timing populated
(`setup_s: 0.334, tool_s: 0.697, checkpoint_s: 0.106`). A 2-task
coding subset with the demo target scores 0/2 — expected and honest,
the scripted provider cannot fix real code.

Tests: `tests/unit/test_evaluation.py` 5 → **15 tests, 15/15 pass**
(kind metadata, ≥20-task suite with both languages, workflow
labelling, report fields, alias/conflict, fixture fail-before/
pass-after with no live model).

**Blocked:** a full 20-task live run needs a real model key; none
exists here. Only the scripted demo provider ran live.

## P0-3 — Speed overhead attribution

Measured first, then made lazy. `RunResult` now carries
`timing: {setup_s, provider_s, tool_s, verification_s, checkpoint_s,
total_s}` (perf_counter, disjoint parts, ms-rounded), plumbed through
`build_context()` → `build_runtime()` → `AgentRuntime`, and emitted
in `daemon run --json` (one line in `cli.py`; also covers `daemon
demo`). `daemon/evaluation.py` pickup was already present from P0-2
(docstring-only change); verified it now populates from the payload.

Measured breakdown (demo provider, trivial task "Say hello",
1-file workspace): setup **0.067–0.080 s**, provider 0.0, tool 0.0,
verification 0.0, checkpoint 0.0, total 0.070–0.082 s. CLI wall
~0.41 s before and after — **the rails were already lazy**.
Mutating task: setup ~0.065 s, tool ~0.011 s, verification
~0.11 s, checkpoint ~0.001 s. Live eval report timing now fully
populated (see P0-2 demo above).

Lazy change made: `ReflexEngine` is now built on first use
(`begin_turn()`), not at `AgentRuntime.__init__` (which read
`.daemon/reflex.json` eagerly). Verified already lazy, pinned by
tests, no change needed: `CheckpointManager` does zero disk I/O at
construction and `create()` runs only inside mutating tools;
worktrees only behind `--worktree`; subagents only on dispatch; MCP
attach connects only enabled+trusted servers. Deliberately left
eager, documented: repomap/index — it is system-prompt content the
model sees on the first request, so deferring it would only move the
cost into `setup_s`, not remove it (bounded: incremental index cache
600 s, symbol cache by mtime/size).

**Conclusion that matters:** setup attributable to unused rails is
~zero. The 175 s vs 96 s benchmark gap was operator setup
(init/doctor/repomap CLI steps), not per-run runtime. Remaining
~0.33 s of the ~0.41 s CLI wall is Python interpreter + imports,
outside runtime scope. Note: eval-report `verification_s` keeps
P0-2's meaning (the evaluator's own verify command); the runtime's
verification time is in the `daemon run --json` payload.

Tests: new `tests/unit/test_timing_lazy.py`, **11 tests, pass 3× in
a row** (timing shape, parts ≤ total, mutating-run attribution,
read-only run creates no checkpoint/worktree artefacts, lazy reflex,
eval pickup maps/keeps-nulls).

## P0-4 — Docs consistency

- Live docs now say v1.0.0. Remaining `0.9.0` mentions are only
  explicitly historical: `docs/handoff.md` (bannered "Historical —
  v0.9.0, superseded by v1.0.0", body kept as the release record),
  `docs/specs/v0.9.0-plan.md` + `v0.9.0-review.md` (historical
  banners, bodies untouched), `CHANGELOG.md` 0.9.0 entries (history),
  and three labelled-historical lines in `docs/status.md`
  (`docs/status.md` itself rewritten as live v1.0.0 status).
  Coordinator grep over README + live `docs/*.md` confirms this.
- New canonical guide `docs/evaluations.md`; README eval section
  expanded; `docs/security.md` documents P0-1 sandbox behaviour.
  Documented: sandbox off by default with `--allow-unsandboxed-shell`
  / `DAEMON_ALLOW_UNSANDBOXED=1` / `--no-shell` and
  fail-closed-when-requested; `daemon eval --target PROFILE=MODEL
  --report out.json`; demo-provider smoke test; `daemon auth add`
  (+ `--base-url` for custom endpoints, never paste a key); workflow
  (scripted) vs coding (22 real tasks) distinction.
- Acceptance: a new user can go from clone → real-model eval run
  using only README (provider setup + eval commands are in README).

## P1 — Head-to-head harness mode + Kaggle

`daemon/compare.py` (new, ~490 lines) + `daemon compare` CLI
subcommand. Same task set, identical model + prompts + timeouts,
against (a) rails-on = default `daemon run`, (b) rails-off/minimal
= same run with `verification.enabled=false` + `sandbox.shell=false`
via a project config baked into throwaway fixture copies, (c) bare
= one direct provider completion, no tools, no repo context.
Reuses `run_evaluations()`; emits one comparison JSON: per-config
pass rate, per-task regressions (passing in one config, failing in
another), total time, total cost, rails-fired per config.

Honest limits, stated in the module docstring, the report `notes`,
and the docs: **checkpoints have no off switch in v1.0.0**
(`build_context` always creates a `CheckpointManager`), so they
still fire in rails-off — the mock run proves it (rails-off:
checkpoint 1, verification 0). **Bare is expected to score 0** on
file-edit tasks; the report records `answer_mentions_expected` as a
diagnostic only, and bare output is never applied. Bare `cost_usd`
is null (no pricing invented).

Live mock run (coordinator, demo provider, `demo_tasks.json`):
rails-on 1/1, rails-off 1/1, bare 0/1, regression
`demo-docstring: passed in [rails-off, rails-on], failed in [bare]`.

Tests: `tests/unit/test_compare.py`, **9 tests, 9/9 pass 3× in a
row** (the coordinator fixed one latent bug the P0-3 agent found
while verifying: `summarize_config` computed
`round(sum(...), 3)` where a sub-millisecond bare run rounds to
`0.0`, `or 0` coerced it to int `0`, failing an `isinstance(…,
float)` assertion in full-suite runs — now `float(...)` wrapped;
plus one ruff import-order fix in a P0-2 fixture test file).

### Kaggle — Benchmarks is the primary route

`kaggle/` folder: `kaggle/tasks/daemon_head_to_head.py` (kbench task
file), `kaggle/run_on_kaggle_cpu.py` (secondary only),
`kaggle/README.md`. **Kaggle was NOT run live here** — no Kaggle
credentials are available to this agent; the task file was
syntax-checked and its SDK usage verified against the installed
`kaggle-benchmarks` 0.6.3 wheel, and the comparison logic was
verified locally with the demo provider.

Adnan's quota (screenshot, 2026-11-30 09:29 EST): GPU **27h 30m /
30h**, TPU **19h 29m / 20h**, AI Daily **$10.00 / $10.00**, AI
Monthly **$100.00 / $100.00**. "AI quota applies to Kaggle
Benchmarks." Kaggle Benchmarks is a Model Proxy ($10/day,
$100/month of inference for frontier models — Google, Anthropic,
DeepSeek, Qwen, …) usable **only inside Benchmarks, not as a
general API key**. GPU/TPU hours are separate from the AI $ quota
(`kaggle quota` = accelerator hours; `kaggle b quota` = AI $ spend).
Free compute otherwise: phone-verified account, no card, no secret
code; weekly quota (GPU T4 x2 ~30 h/week, resets Sat 00:00 UTC;
CPU notebook 4 cores / ~30 GB RAM / 20 GB disk, 12 h sessions).

How it works: `kaggle b auth` (short-lived Model Proxy token:
`MODEL_PROXY_URL`, `MODEL_PROXY_API_KEY`, `MODEL_PROXY_EXPIRY_TIME`),
`kaggle b init -y`, `kaggle b t push
kaggle/tasks/daemon_head_to_head.py`, `kaggle b t run -m
anthropic/claude-sonnet-4-5`, `kaggle b t status/log/download`,
`kaggle b quota`. The task file stores DAEMON profile
`custom#kaggle` via `daemon auth add --label kaggle --env
MODEL_PROXY_API_KEY --base-url "$MODEL_PROXY_URL/openapi"
--no-verify` and runs `daemon compare --target
custom#kaggle=<model>`. Cost guard: 3-task default,
`max_completion_tokens=2048`; estimate ~$0.35 default / ~$2.60
full 22-task suite (labelled estimate, prices vary). DAEMON evals
are CPU work calling the model API — run on CPU; GPU only if
running an open model locally on the T4s.

**Unverified assumption, flagged in the task file + README:** proxy
env vars being present *inside* a run (inferred from `kbench.llm`
being built from them at import). If absent, the task records
daemon configs as `not_run` with the reason and runs bare-only via
`kbench.llm.prompt` — it never fakes them. A full DAEMON harness
run **can** be expressed as a kbench task via the proxy wiring
above; that is the implemented design. The `eval-hardening` branch
must be **pushed** first (the task clones it at run time;
`DAEMON_REPO`/`DAEMON_REF` overridable).

## Files changed (branch `eval-hardening`, uncommitted)

19 tracked files modified (1,400 insertions, 84 deletions) + new
files: `daemon/compare.py`, `docs/evaluations.md`, `kaggle/`
(README, `tasks/daemon_head_to_head.py`,
`run_on_kaggle_cpu.py`), 20 new eval fixtures under
`daemon/evals/fixtures/`, `tests/test_sandbox_failsafe.py`,
`tests/unit/test_compare.py`, `tests/unit/test_timing_lazy.py`.
Full `git diff --stat` is in the repo; `git status` is clean apart
from the branch work and the pre-existing untracked
`daemon_agent.egg-info/`.

Notable: `daemon/cli.py` (+142) carries three additive hunks
(P0-1 run/demo flags, P0-2 `--report`, P1 `compare` subcommand) —
all three survived concurrent editing (one mid-task overwrite of
the `--report` hunk was re-applied and re-verified).

## Tests — coordinator-verified totals

New tests added: **45** (failsafe 15, evaluation +10, timing 11,
compare 9). Targeted runs, verified by the coordinator:
- `test_sandbox_failsafe` + `test_evaluation` + `test_timing_lazy`
  + `test_compare`: **50/50 pass** (compare 9/9 pass 3× in a row
  after the float fix).
- `ruff check daemon tests kaggle`: **clean** ("All checks passed!").
  Note: `ruff format --check` flags pre-existing files — the repo's
  `pyproject.toml` configures lint only (no format gate), so format
  is not the bar; no whole-file reformats were done (one agent
  briefly did and reverted it).

Full suite (coordinator, this host): **725 tests — 671 passed,
53 failed, 1 skipped.** The 53 failures are **byte-identical to
pristine HEAD `5ecd0bb`** (compared in a HEAD worktree, same
collection, `comm` diff empty both ways): **0 regressions, 0
fixes.** They are pre-existing/environmental — mostly integration
tests hitting mock servers through this host's egress proxy
(`httpx.InvalidURL: Invalid port: ':1]'`: agent-runtime 10,
openai-compat 9, anthropic 7, gemini 6, e2e 6, mcp 4, auth-flow 4,
research 3, optimization 2, plus 1 unit test and 5 repl errors).
Two child agents reported different full-suite counts (P0-1: ~7,
P0-3: 59 vs 58); both were under/over-counts from different
invocations — the coordinator's HEAD-worktree comparison above is
the authoritative number. Two transient flakes were seen and
reported, not hidden: one `test_eval_demo_target…` failure that
did not reproduce, and one `test_research_notes_are_allowed`
failure that passed on rerun.

## What the coordinator verified live (not just claimed)

- `daemon doctor`: 22 checks, 13 ok / 4 warnings / 0 failures, new
  rows present.
- Fail-closed policy, all three paths, monkeypatched no-backend
  (host install untouched): disabled / opt-in runs / `--no-shell`
  disables.
- `daemon eval --report` (demo suite): 1/1, suite-kind label on
  stderr, timing populated from the runtime.
- `daemon compare` (demo suite): rails-on 1/1, rails-off 1/1,
  bare 0/1, regression recorded.
- Fixtures spot-checked: `write-regression-test-divide` and
  `js-fix-array-sum` both fail-before / pass-after.
- `daemon compare --help`, `daemon --version` (1.0.0), `py_compile`
  on all Kaggle + compare files.
- `git status` / `git diff --stat` — all work on `eval-hardening`,
  nothing pushed.

## Blocked / not done (explicit)

1. **Full 20+ task live run:** needs a real model key; none exists
   here. Only the scripted demo provider ran live.
2. **Kaggle live run:** no Kaggle credentials available to this
   agent; Benchmarks task not executed on Kaggle infra. See next
   section.
3. **`plan_for()` legacy path** (verify/codeintel direct `run_shell`
   callers) not fail-closed — flagged above.
4. **Checkpoints have no off switch** in v1.0.0, so rails-off still
   fires them — documented in compare.py, not silently worked
   around.
5. **Pre-existing full-suite failures (53)** are environmental
   (egress proxy), not caused by this work; not fixed here (out of
   scope, would be drive-by refactors).

## Next: Kaggle real-model run

This was **not** run live here. To run it, Adnan needs to:

1. Have the `eval-hardening` branch pushed (currently local-only,
   uncommitted — needs his approval to push; nothing was pushed by
   this work).
2. On his machine (or Kaggle): `pip install kaggle`, then
   `kaggle b auth` (fetches the short-lived Model Proxy token —
   no paid key, no secret code; it uses his Kaggle AI quota:
   $10/day, $100/month, currently $10.00/$10.00 daily and
   $100.00/$100.00 monthly available per his screenshot).
3. `kaggle b init -y`, `kaggle b t push
   kaggle/tasks/daemon_head_to_head.py`, then
   `kaggle b t run -m anthropic/claude-sonnet-4-5` (or another
   model from `kaggle b t models`), then `kaggle b t download`
   for the comparison JSON. Check `kaggle b quota` before/after.
4. No API key needs to be pasted anywhere — the Model Proxy token
   comes from `kaggle b auth`, and the task reads it from env
   (`MODEL_PROXY_URL`, `MODEL_PROXY_API_KEY`). The old
   notebook-with-`ANTHROPIC_API_KEY`-secret plan is superseded;
   the CPU notebook script in `kaggle/` is secondary only, for
   running with your own key if you ever want that route.
5. Cost guard is built in: 3-task default (~$0.35 estimate),
   `max_completion_tokens=2048`; full 22-task suite ~$2.60
   estimate. Stay under the $10/day cap.
6. One known unknown: whether the proxy env vars are present
   *inside* a Benchmarks run. If they are not, the task records
   the daemon configs as `not_run` with the reason instead of
   faking results — check the downloaded JSON for that before
   trusting it.
