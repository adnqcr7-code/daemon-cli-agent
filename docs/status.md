# Daemon — project status

_Last updated 2026-11-30 (v1.0.0 released; `eval-hardening` branch,
base v1.0.0). The v0.9.0 record below the fold is history — see
`docs/handoff.md` for the full v0.9.0 release record._

- **Version:** 1.0.0 — `pyproject.toml` and `daemon/__init__.py` both
  read `1.0.0`; `daemon --version` prints `daemon 1.0.0`; tag `v1.0.0`
  at `5ecd0bb`. One version everywhere: CLI, desktop frontend, and
  Tauri shell are all 1.0.0 (see `CHANGELOG.md`).
- **Shipped in v1.0.0:** the full app — the pre-1.0 testable CLI (event
  kernel, selftest, front door, plan mode, environments, diffs/undo,
  container-first sandbox) plus the Daemon Desktop shell — Agent
  Studio (custom specialists), Tool Registry (built-in tools and MCP
  servers), and Windows NSIS / Arch AppImage build paths.
- **In progress on `eval-hardening`:** eval hardening (P0/P1).
  P0-1 sandbox fail-safe (`--allow-unsandboxed-shell` /
  `DAEMON_ALLOW_UNSANDBOXED=1` / `--no-shell` on `daemon run`/`demo`;
  doctor now 22 checks incl. "shell tool" and "command classifier").
  P0-2 real coding suite: `daemon/evals/tasks.json` is 22 real coding
  tasks (20 Python + 2 JavaScript via node); `v090_tasks.json` (12)
  and `demo_tasks.json` (1) are labelled `workflow` (scripted
  provider — does not measure model intelligence); `daemon eval
  --report PATH` emits per-task pass/fail, elapsed, tokens, cost,
  retries, rails fired and a timing breakdown. P0-4 docs consistency
  + P1 head-to-head comparison (`daemon compare`, `daemon/compare.py`)
  and Kaggle Benchmarks route (`kaggle/`) land with this update.
- **Verification (v0.9.0 gate, 2026-11-25, historical):** suite 680
  collected — 679 pass, 1 skip, 0 fail; ruff clean; evals 12/12
  offline. Hostile review round 4: **0 FAILs, release unblocked**
  (`docs/specs/v0.9.0-review.md`).
- **Selftest on this machine: PARTIAL** (7 pass, 1 skip, 0 fail) — the
  model leg SKIPs with no credentials configured. Never PASS on an
  untested leg: a PASS verdict needs a credential-bearing machine
  (`daemon auth add`, then `daemon selftest`).
- **Container backend: not proven live on this host** — Podman is not
  installed system-wide and the kernel rejects container namespaces;
  selection degrades to bwrap and says so. Live container proof needs
  a machine with a working Podman/Docker runtime plus
  `sandbox.container_image` set.
- **Secrets:** triaged 2026-11-24 — no real API key exists in the tree or
  any history; all `sk-ant` matches are redactor patterns and test
  fixtures.
- **Known gates for future work:** Reflex Phase 2 must capture structured
  tool metadata instead of parsing tool-output text before any new
  capability is built on it (review #5, finding R5-1). Hard signals stay
  off until then.
