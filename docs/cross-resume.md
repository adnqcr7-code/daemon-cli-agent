# Shared session smoke test

Passed on Debian 13, Python 3.12, with the offline demo provider and Qt
offscreen. Both CLI processes used the installed editable entry point. The
desktop used the real PySide6 window and session service. HOME, DAEMON_HOME,
XDG_CONFIG_HOME and the project folder were isolated in a temporary directory.

1. Started `daemon --plain`, declined the optional scripted edit, sent
   `first from CLI`, then `/exit`. Loaded the session ID via
   `Session.list_sessions()`.
2. Created `QApplication([])` and `Window(root)`, called `show()`, waited
   for the initial connection, then called `w.open(root, sid)`. Processed
   events while `w.busy` with a 30-second deadline for each operation.
   Verified the displayed transcript contained the first prompt and the
   session ID matched. Called `w.prompt.setText("second from Qt")` and
   `w.send()`, waited for completion and checked for a nonempty reply.
   Called `w.close()` and ran the Qt event loop through shutdown.
3. Started a fresh `daemon --plain --session 20261231-021259-5342aa` in
   the same project, declined the optional edit again, sent
   `third from CLI` and exited. Verified the banner ID and reloaded the
   journal with `Session.load(sid)`. All three user prompts matched in
   order, with three nonempty assistant replies.

Captured output from the test driver follows.

```text
['session 20261231-021259-5342aa · /tmp/tmptsihyx9t/project']
created 20261231-021259-5342aa ['first from CLI']
Qt loaded 20261231-021259-5342aa Demo · scripted   /   demo-scripted   ▾ first from CLI
Qt sent ['first from CLI', 'second from Qt']
['session 20261231-021259-5342aa · /tmp/tmptsihyx9t/project']
journal 20261231-021259-5342aa ['first from CLI', 'second from Qt', 'third from CLI']
roles ['user', 'assistant', 'user', 'assistant', 'user', 'assistant']
```

This test exercised sequential session ownership. It did not test simultaneous
writers, network credentials or the graphical session picker.
