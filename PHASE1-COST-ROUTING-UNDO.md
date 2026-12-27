# Phase 1 — cost ledger, cheap-first routing, undo fix (2026-12-09)

Local only, uncommitted. Ideas borrowed from the owner's other repos:
`model-cost-ledger` (per-request ledger) and `kairos` (model routing).

## 1. Cost ledger — `daemon/cost_ledger.py`
- Append-only JSONL at `<workspace>/.daemon/cost-ledger.jsonl`: one
  `request` line per provider usage event (request/run id, timestamp,
  model/provider, input/output tokens, cache read/creation tokens,
  latency, estimated cost, outcome, route tier) plus one
  `run_outcome` line (`completed`/`interrupted`) per run.
- Cache tokens are recorded only when the provider usage payload
  exposed them (flat extras like `cache_read_input_tokens`,
  `cached_tokens`); otherwise `null` = unknown, never invented as 0.
- Costs are estimates from the local price catalog and labelled
  `cost_is_estimate: true`; unknown pricing stays `null`.
- `CostLedger.summary()` / `summarize(entries)` recompute all
  aggregates from raw entries: totals, per-model buckets, unknown
  counts, and estimated cost per successful (completed) run.
- Config: `optimization.cost_ledger.enabled` (default `true`).
  A ledger write failure is logged and never breaks the run.

## 2. Cheap-first routing — `daemon/agent/routing.py`
- Deterministic policy, **opt-in**: set
  `optimization.routing.enabled = true` and `models.cheap = "<id>"`
  (same provider/adapter as the primary model).
- Simple tasks (search/summarize/classify/short questions, no edit
  verbs, ≤ `optimization.routing.simple_max_chars`, default 600) go
  to the cheap model; complex tasks stay on the primary.
- Escalation: after `optimization.routing.escalate_after_failures`
  (default 2) failed tool calls, the rest of the run uses the primary.
- Routing off / no cheap model / cheap == primary ⇒ behaviour
  unchanged. A routed cheap model's cost is recorded as unknown
  (its pricing is not in the runtime), never priced as the primary.
- No live savings claimed: measure with the ledger on a real run.

## 3. Undo-index fix — `daemon/checkpoints.py`
- Bug: a checkpoint created via `CheckpointManager` outside a full
  run (run_id=None) emitted no event, so `daemon undo --list` showed
  nothing and undo by id failed.
- Fix: each checkpoint dir gets a `.daemon-checkpoint.json` sidecar
  (id, files, created_files, reason, workspace, timestamp);
  `list_undoable()` merges event-indexed checkpoints with the
  on-disk store (event entries win duplicates; sidecars naming
  another workspace are ignored). `list_from_events()` remains as a
  back-compat alias. Restore/diff/list exclude the sidecar itself,
  and unrelated files created after the checkpoint are preserved.

## Overhead (local, deterministic, no paid model)
- Ledger append ≈ 36 µs/entry; summarize 1,000 entries ≈ 1.2 ms.
- Routing decision ≈ 3 µs/call. Undo list (1 checkpoint) ≈ 0.08 ms.

## Limits
- Cache-token capture depends on providers exposing flat usage
  extras; nested cache details are not yet parsed.
- Routing switches model id on the same adapter only; cross-provider
  cheap models and cheap-model pricing lookup are future work.
- Ledger `outcome` for requests is `ok` when usage was reported;
  provider errors without usage produce no request line.
