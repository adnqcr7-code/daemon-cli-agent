# DAEMON desktop engineering log

Clean clone, fast-forwarded local codex/desktop-v1 from main (5ecd0bb still includes Tauri) to origin/eval-hardening 420b1e3, matching the supplied December brief. Pack contains art and instructions only. Debian 13 x86_64, Python 3.12.14, editable dev + repl install. No Arch, Dell GPU or physical display results.

Baseline under concurrent test load measured 216 ms for daemon --help, 2.138 s to first demo offer in a fresh PTY with DAEMON_NO_ANIM=1. The EOF launch took 3.011 s including teardown. Ruff 0.17.8 reported one I001 in tests/unit/test_designs.py. Full pytest --durations=8 -ra started before edits, counts to follow.

## Integration boundary

daemon.context.build_context resolves auth, provider registry, model, sandbox policy, project index, permissions and session. DaemonContext.build_runtime binds AgentRuntime to AgentUI callbacks. AgentRuntime.run streams adapter.chat events, dispatches ToolRegistry calls via PermissionEngine and journals messages and usage through Session. Mutators create CheckpointManager snapshots. daemon.events is a redacted SQLite replay log, deliberately best effort, unsuitable for blocking decisions or live token transport. daemon.ui.repl currently owns the event loop and binds the terminal renderer both as callback target and approver. Wrap the context and runtime together, with a live callback adapter and cancellable turn, retaining the existing journal and checkpoint store.
