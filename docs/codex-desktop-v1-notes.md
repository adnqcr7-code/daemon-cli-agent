# DAEMON desktop engineering log

Clean clone, fast-forwarded local codex/desktop-v1 from main (5ecd0bb still includes Tauri) to origin/eval-hardening 420b1e3, matching the supplied December brief. Pack contains art and instructions only. Debian 13 x86_64, Python 3.12.14, editable dev + repl install. No Arch, Dell GPU or physical display results.

Baseline under concurrent test load measured 216 ms for daemon --help, 2.138 s to first demo offer in a fresh PTY with DAEMON_NO_ANIM=1. The EOF launch took 3.011 s including teardown. Ruff 0.17.8 reported one I001 in tests/unit/test_designs.py. Full pytest --durations=8 -ra started before edits, counts to follow.

## Integration boundary

daemon.context.build_context resolves auth, provider registry, model, sandbox policy, project index, permissions and session. DaemonContext.build_runtime binds AgentRuntime to AgentUI callbacks. AgentRuntime.run streams adapter.chat events, dispatches ToolRegistry calls via PermissionEngine and journals messages and usage through Session. Mutators create CheckpointManager snapshots. daemon.events is a redacted SQLite replay log, deliberately best effort, unsuitable for blocking decisions or live token transport. daemon.ui.repl currently owns the event loop and binds the terminal renderer both as callback target and approver. Wrap the context and runtime together, with a live callback adapter and cancellable turn, retaining the existing journal and checkpoint store.

## Integration report by Codex

**Progress report, not V1 sign-off.** Local branch only. The pack's FORK.md and studio source were read before UI work. No old desktop code was restored. PySide6 Essentials supplies native widgets, Qt filesystem watching and nearest-neighbour QPainter rendering of the existing indexed studio frames. This uses the Qt raster path in place of QML for the small animated surface.

### What runs

- The terminal owns stdin only during an active turn. Cancellation drains child pipes, kills the shell process group, persists partial assistant text and closes pending tool batches with an interruption record. The original narrow-spinner failure was fixed. The budget checks stored usage before the next request and after reporting. Script mode accepts stdin via `daemon run --answer-only -`.
- SessionService owns the active message task. The CLI uses a terminal binding, while Qt consumes LiveEvent notifications on the main thread from a single worker and asyncio loop. The live event kinds and fields are defined in daemon/events.py. Approval ids resolve a pending decision once, on that same loop. Only an explicit affirmative decision grants access. The existing SQLite journal remains separate from transient stream events.
- The desktop uses real projects, session storage, configured provider profiles, streamed responses, read-only file previews, activity cards, diff review, permission prompts and checkpoint restore. Settings can add a catalog profile and adjust motion, build model and budget. The Agents tab launches a read-only reviewer. Fork has a separate playground. See [CLI smoke](cli-smoke.md), [shared session proof](cross-resume.md), [Fork captures](fork-proof.md) and [install guide](desktop-install.md).

### Test record

The initial test process on main was superseded when the matching December branch was identified. A separate pristine archive of 420b1e3 confirmed the same baseline as the initial December run. The Python command was `pytest --durations=8 -ra`. Baseline Ruff reported I001 and only import ordering changed in that test. No tests were deleted, skipped or weakened. Slowest baseline calls included the full workflow at 27.21 s and the packaged eval at 10.01 s. Timings include concurrent development workloads.

An intermediate run had 857 passes and two failures. The newly enforced sandbox correctly hid the host venv. Debian's system Python had no pytest. I supplied pytest 9.2.0 to system Python using a read-only mount in a private namespace, as detailed in [the CLI log](cli-smoke.md). Bubblewrap still wrapped actual agent commands. The Arch instructions install python-pytest. The final full run collected 862 tests. During that run I adjusted desktop presentation and added the separate Qt smoke driver. The updated desktop passed that driver on both display backends.

```text
1 failed, 833 passed in 259.73s (0:04:19)
============================= slowest 8 durations ==============================
8.34s call     tests/unit/test_selftest.py::test_leg_timeout_fails_named
6.77s call     tests/unit/test_selftest.py::test_full_selftest_is_partial_without_credentials
6.33s call     tests/unit/test_selftest.py::test_selftest_cli_json
6.28s call     tests/unit/test_sandbox_backends.py::test_selftest_leg_live_on_this_host
6.24s call     tests/e2e/test_full_workflow.py::test_full_workflow
5.89s call     tests/unit/test_selftest.py::test_broken_install_fails_with_leg_named
5.73s call     tests/unit/test_events.py::test_replay_identical_twice_byte_identical
5.38s call     tests/unit/test_demo_provider.py::test_cli_run_provider_demo_flag
862 passed in 187.76s (0:03:07)
All checks passed!
```

### Performance and desktop smoke

New-process, warm filesystem cache samples on a Debian VM under load. No physical GPU or HDMI data. A startup profile showed an unrelated container CLI probe taking 2.0 seconds. Shell startup now probes its actual bubblewrap backend, leaving container discovery to diagnostics. Three fresh installed CLI processes with separate homes, DAEMON_NO_ANIM=1, zero driver keystroke delay, measured in seconds from spawn to help exit, demo offer and the input prompt after declining.

```text
help 0.26162573800002065
offer 0.7292489870001191
prompt 0.7306167350000123
help 0.39095136800006003
offer 0.7703424339999856
prompt 0.7708559239999886
help 0.2704765399998905
offer 0.7011672570001792
prompt 0.7016925670000091
```

The X11 run used an installed wheel in a fresh temporary home and Xorg's dummy driver. The Wayland run used the source checkout with Weston 14 headless and Pixman. The driver creates a temporary project and DAEMON_HOME, requires the demo provider and full sandbox, previews a.py, grants the docstring edit and verification, restores it, resumes, runs the reviewer, then interrupts a real 25-second pytest fixture after a disk marker confirms it started. It checks interrupted status, undoes and resumes again. It also opens Settings and the masked profile dialog without submitting a key. Each backend produced 17 captures. Qt times begin immediately before constructing Window, excluding Python and Qt imports. Stop includes the test driver's 10 ms poll. The labels below are raw driver output.

```text
X11
visible 1.196721117999914
Ready startup
ready 1.5537978319999866
Ready success
Ready success
Ready success
Ready merge
verification started True run_tests
Stopped idle
stop 0.07707733200004441
Ready idle
Ready idle
Wayland
visible 0.35589113499997893
Ready startup
ready 0.6072140060000493
Ready success
Ready success
Ready success
Ready merge
verification started True run_tests
Stopped idle
stop 0.12571991300001173
Ready idle
Ready idle
```

For the entire offscreen process, idle used 2.89% of one logical CPU and 102.0 MiB RSS. Sleeping used 3.11% and 102.6 MiB. The near-zero target was missed. Playground proof is a stepped capture of the actual widget, not a recording of every lifecycle transition in a live provider session.

### Known limits and risks

- No Arch, Dell, HiDPI hardware, menu discovery on the target desktop or external display validation. No paid model requests, live credential writes or keyless network checks. Real-provider streaming, billing and profile switching need validation. Scripted demo replies are not representative of normal latency.
- The service migration covers primary turns and checkpoint restore. The CLI still binds the existing renderer and retains direct specialized plan, research, session and MCP paths. Qt has no connected MCP workflow. Some diagnostics can report unverified status only. The manual CLI ! escape is still a direct host command. Configured sessions enforce sandbox policy, while direct library use without a policy retains legacy behavior. Defunct bubblewrap processes parented by PID 1 were observed during concurrent test runs. Their origin was not isolated. The tested terminal child-process checks passed, but zero system-wide zombies is unproven.
- Session budgets are reactive to provider usage. A request may overshoot, unpriced or missing usage cannot be charged reliably, and older journals lack cost history. A single process cannot guarantee a provider-side spending ceiling. CLI permission rules can allow checkpointed edits by default. The CLI denial smoke explicitly required review of edit_file.
- Desktop approval covers whole requests. Shell effects are not all checkpointed. Undo is limited to the latest new checkpoint in this window, and restore can overwrite later changes. Confirm the target. The desktop supports one manually launched reviewer, not arbitrary parallel fan-out. Regeneration sends another turn. The file tree watches disk but an open preview requires reopening to refresh. The theme is fixed and window size is remembered. The picker supports catalog providers, with custom endpoints left to the CLI.
- No claim of animation polish on the target display. Idle and sleep need profiling. Rare animations are available for preview only. Installer removes application files and deliberately preserves shared config, credentials and sessions.

### On the Dell

From the branch root follow [the one Arch install flow](desktop-install.md). Open a disposable project with `daemon-desktop "$PWD"` and use Ctrl K for commands. For automation after installation, run the following from the checkout in each matching graphical session. Use a new output directory each time.

```bash
PYTHON="${XDG_DATA_HOME:-$HOME/.local/share}/daemon-agent-v1/venv/bin/python"
QT_QPA_PLATFORM=wayland "$PYTHON" scripts/desktop-smoke.py /tmp/daemon-wayland
QT_QPA_PLATFORM=xcb "$PYTHON" scripts/desktop-smoke.py /tmp/daemon-x11
```

### Three next steps

1. Run the same display and install checks on the Dell, trace idle CPU and process reaping, then tune frame scheduling and scaling there.
2. Finish moving specialized terminal paths and MCP onto the service. Audit permissions and sandbox behavior on every subprocess path.
3. Exercise a configured provider with an approved budget, test interrupted usage reporting and session accounting, and extend reviewer lifecycle support to concurrent children.

Integration and report by Codex. No remote changes.
