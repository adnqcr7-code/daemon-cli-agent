"""Phase 1: cost ledger, cheap-first routing, undo outside a run."""

from __future__ import annotations

import asyncio
import json

from click.testing import CliRunner

from daemon.agent.routing import RoutingPolicy
from daemon.checkpoints import CheckpointManager
from daemon.cli import main
from daemon.config import Config
from daemon.cost_ledger import (
    CostLedger,
    request_entry,
    run_outcome_entry,
    summarize,
)
from daemon.providers.types import Usage

# ------------------------------------------------------------------ ledger

def test_ledger_append_and_summary_reproducible(tmp_path):
    ledger = CostLedger(tmp_path)
    usage = Usage(input_tokens=1000, output_tokens=200,
                  extra={"cache_read_input_tokens": 400})
    assert ledger.append(request_entry(
        run_id="run-1", model="m-cheap", provider="p", usage=usage,
        estimated_cost_usd=0.001, latency_s=0.5, route="cheap"))
    # No cache fields exposed -> unknown (None), never invented as 0.
    assert ledger.append(request_entry(
        run_id="run-1", model="m-cheap", provider="p",
        usage=Usage(input_tokens=500, output_tokens=100),
        estimated_cost_usd=None, latency_s=0.25, route="cheap"))
    assert ledger.append(run_outcome_entry(run_id="run-1",
                                           outcome="completed"))
    assert ledger.append(request_entry(
        run_id="run-2", model="m-big", provider="p",
        usage=Usage(input_tokens=10, output_tokens=5),
        estimated_cost_usd=0.01))
    assert ledger.append(run_outcome_entry(run_id="run-2",
                                           outcome="interrupted"))

    entries = ledger.entries()
    assert len(entries) == 5
    assert entries[0].cache_read_tokens == 400
    assert entries[0].cost_is_estimate is True
    assert entries[1].cache_read_tokens is None
    assert entries[1].estimated_cost_usd is None

    summary = ledger.summary()
    assert summary == summarize(entries)  # reproducible from entries
    assert summary.requests == 3
    assert summary.runs == 2
    assert summary.successful_runs == 1
    assert summary.input_tokens == 1510
    assert summary.output_tokens == 305
    assert summary.cache_read_tokens_known == 400
    assert summary.cache_unknown_requests == 2
    assert summary.estimated_cost_usd == 0.011
    assert summary.cost_unknown_requests == 1
    # Only run-1 completed: its known estimated cost / 1 run.
    assert summary.estimated_cost_per_successful_run_usd == 0.001
    assert summary.by_model["m-cheap"]["requests"] == 2
    # Ledger lives under .daemon/ and is append-only JSONL.
    lines = (tmp_path / ".daemon" / "cost-ledger.jsonl").read_text(
        "utf-8").strip().splitlines()
    assert len(lines) == 5
    assert json.loads(lines[0])["kind"] == "request"


def test_ledger_no_completed_run_cost_per_success_is_none(tmp_path):
    ledger = CostLedger(tmp_path)
    ledger.append(request_entry(
        run_id="r", model="m", provider="p",
        usage=Usage(input_tokens=1, output_tokens=1),
        estimated_cost_usd=0.5))
    assert ledger.summary().estimated_cost_per_successful_run_usd is None


def test_ledger_skips_corrupt_lines(tmp_path):
    ledger = CostLedger(tmp_path)
    ledger.append(run_outcome_entry(run_id="r", outcome="completed"))
    with ledger.path.open("a", encoding="utf-8") as handle:
        handle.write("not json\n")
    assert len(ledger.entries()) == 1


# ----------------------------------------------------------------- routing

def _policy(**overrides) -> RoutingPolicy:
    base = dict(enabled=True, cheap_model="cheap-1",
                escalate_after_failures=2, simple_max_chars=600)
    base.update(overrides)
    return RoutingPolicy(**base)


def test_routing_off_or_unconfigured_is_unchanged():
    for policy in (RoutingPolicy(), _policy(enabled=False),
                   _policy(cheap_model=None),
                   _policy(cheap_model="primary-1")):
        decision = policy.decide("summarize this file",
                                 primary_model="primary-1")
        assert decision.model_id == "primary-1"
        assert decision.tier == "primary"
        assert not decision.escalated


def test_routing_simple_goes_cheap_complex_stays_primary():
    policy = _policy()
    cheap = policy.decide("search for where config is loaded",
                          primary_model="primary-1")
    assert (cheap.model_id, cheap.tier) == ("cheap-1", "cheap")
    assert policy.decide("summarize README.md",
                         primary_model="primary-1").tier == "cheap"
    assert policy.decide("what is a checkpoint?",
                         primary_model="primary-1").tier == "cheap"
    for task in ("fix the failing parser test",
                 "implement cheap-first routing",
                 "refactor the runtime",
                 "x" * 700,
                 "explain ```code``` then edit it"):
        decision = policy.decide(task, primary_model="primary-1")
        assert decision.tier == "primary", task
        assert decision.model_id == "primary-1"


def test_routing_escalates_after_failures():
    policy = _policy()
    assert policy.decide("list the files", primary_model="primary-1",
                         failures=1).tier == "cheap"
    decision = policy.decide("list the files", primary_model="primary-1",
                             failures=2)
    assert decision.tier == "primary"
    assert decision.escalated is True


def test_routing_policy_from_config_defaults_off(tmp_path):
    config = Config.load(tmp_path)
    policy = RoutingPolicy.from_config(config)
    assert policy.enabled is False
    assert policy.cheap_model is None
    assert config.get("optimization.cost_ledger.enabled") is True


# -------------------------------------------------------------------- undo

def test_undo_outside_run_checkpoint_listed_and_restored(tmp_path):
    """Regression (2026-12-09): checkpoint via CheckpointManager with
    no run_id was invisible to `daemon undo --list` / undo by id."""
    workspace = tmp_path / "ws"
    (workspace / "ledger").mkdir(parents=True)
    pricing = workspace / "ledger" / "pricing.py"
    pricing.write_text("FIXED\n", encoding="utf-8")

    async def go():
        manager = CheckpointManager(workspace)  # no run_id: outside a run
        checkpoint = await manager.create(
            [pricing], reason="pre-vendor-patch")
        # Vendor patch breaks pricing and adds an unrelated file.
        pricing.write_text("BROKEN STUB\n", encoding="utf-8")
        (workspace / "vendor.txt").write_text("vendor\n", encoding="utf-8")

        listed = manager.list_undoable()
        assert [item["checkpoint_id"] for item in listed] == [checkpoint.id]
        assert listed[0]["source"] == "disk"
        assert listed[0]["reason"] == "pre-vendor-patch"
        assert manager.resolve_undo(checkpoint.id) == checkpoint.id
        assert manager.resolve_undo(None) == checkpoint.id
        report = await manager.restore_report(
            manager.resolve_undo(checkpoint.id))
        assert report.restored == 1
        return checkpoint.id

    checkpoint_id = asyncio.run(go())
    assert pricing.read_text("utf-8") == "FIXED\n"
    # Unrelated file created after the checkpoint is preserved.
    assert (workspace / "vendor.txt").read_text("utf-8") == "vendor\n"
    # Meta sidecar never leaks into the workspace as a restored file.
    assert not (workspace / ".daemon-checkpoint.json").exists()

    # And through the real CLI surface.
    listed = CliRunner().invoke(main, ["undo", "--list",
                                       "-w", str(workspace)])
    assert listed.exit_code == 0, listed.output
    assert checkpoint_id in listed.output
    pricing.write_text("BROKEN AGAIN\n", encoding="utf-8")
    restored = CliRunner().invoke(
        main, ["undo", checkpoint_id, "--yes", "-w", str(workspace)])
    assert restored.exit_code == 0, restored.output
    assert pricing.read_text("utf-8") == "FIXED\n"
    assert (workspace / "vendor.txt").exists()


def test_undo_unknown_id_still_refuses(tmp_path):
    workspace = tmp_path / "ws"
    workspace.mkdir()
    result = CliRunner().invoke(
        main, ["undo", "nope-nope", "--yes", "-w", str(workspace)])
    assert result.exit_code != 0
    assert "No checkpoint" in result.output
    listed = CliRunner().invoke(main, ["undo", "--list",
                                       "-w", str(workspace)])
    assert listed.exit_code == 0
    assert "No checkpoints recorded" in listed.output


def test_runtime_demo_run_writes_ledger(tmp_path):
    """Runtime integration: a real (offline demo) run appends request
    + run_outcome ledger entries; routing stays off by default."""
    workspace = tmp_path / "ws"
    workspace.mkdir()
    (workspace / "a.py").write_text(
        "def add(a, b):\n    return a + b\n", encoding="utf-8")
    result = CliRunner().invoke(main, [
        "demo", "add a docstring to a.py", "--yes", "-w", str(workspace)])
    assert result.exit_code == 0, result.output
    ledger = CostLedger(workspace)
    entries = ledger.entries()
    kinds = [entry.kind for entry in entries]
    assert "request" in kinds
    assert kinds[-1] == "run_outcome"
    assert entries[-1].outcome == "completed"
    request = next(e for e in entries if e.kind == "request")
    assert request.run_id
    assert request.route is None  # routing off: unchanged behaviour
    assert request.cache_read_tokens is None  # demo exposes no cache data
    summary = ledger.summary()
    assert summary.successful_runs == 1
    assert summary.requests >= 1
