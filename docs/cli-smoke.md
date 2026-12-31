# CLI smoke on Linux

Tested the CLI at 8bdb8cc in Debian 13, Python 3.12.14, in an empty temporary
workspace with isolated HOME and PATH. No provider credentials or network
provider checks. Installed a non-editable wheel from the working tree with
`uv venv "$V"` and `uv pip install --python "$V/bin/python" '.[repl]' pexpect`.
Pexpect drove a 110 × 35 pseudo-terminal with TERM=xterm-256color and
PROMPT_TOOLKIT_NO_CPR=1.

## Fresh processes

Single elapsed samples measured from spawn with a monotonic clock, without
flushing the OS cache. Help finished in 0.373 s and doctor in 1.491 s, both
with exit code 0. Bare launch showed the demo offer at 1.951 s. The prompt
appeared at 2.013 s including the driver's 50 ms delay before answering n.

Selected output from `daemon doctor`

```text
[ok]   python                 Python 3.12.14 on Linux 6.18.64 (x86_64)
[--]   config                 no user/project file, defaults available
[!!]   profiles               none configured - run 'daemon auth add'
[ok]   shell sandbox          enabled - bubblewrap filesystem + network namespace isolation (probed working)
[ok]   shell tool             enabled - sandboxed via bwrap (full isolation)
[--]   mcp                    no servers configured
23 checks: 13 ok, 4 warnings, 0 failures
```

The other warnings covered missing optional keyring and cryptography packages
and the resulting file-only credential storage.

## One interactive demo session

Created a.py containing `def hello():` and an indented `return 1`. To require
review of the demo edit, added this user rule before launching the REPL.

```toml
[[permissions.rules]]
tool = "edit_file"
effect = "ask"
```

1. Sent `hello` and received the scripted explanation.
2. Sent `document a.py`, saw the proposed diff and selected No via arrow
   and Enter. The file stayed byte-identical.
3. Repeated `document a.py` and accepted. The file gained the docstring
   `"""Hello."""`. Confirmed `/undo` with y, compared the file with its
   original contents and left with `/exit` (exit 0).

Selected output with terminal control codes removed

```text
• Denied Edit file a.py
+    """Hello."""
• [daemon verification] verification passed — compileall (1 file(s)): passed (ok)
restored 1 file(s)
```

## Mid-tool interruption

The built-in demo never requests a shell. A separate temporary Python driver
overrode the demo adapter's first response in memory to request a real
`run_command` and invoked the installed CLI entry point. Used a second
ask rule for `run_command`. Each of two fresh PTYs accepted the command
`echo started > started; sleep 7; echo leaked > leaked` and waited for the
first marker before sending a key. Both printed `Run cancelled.`, answered a
follow-up `hello` and exited 0. The prompt returned in 87 ms for Esc and
71 ms for Ctrl-C, including the driver's delay. Neither produced the late
marker after 7.5 s. This checks interrupted execution, not zombie counts.

In an earlier control run without the second rule, the compound command
ran inside bubblewrap without prompting. The stock classifier allows this
example. The explicit ask rules are important for reproducing this review flow.
