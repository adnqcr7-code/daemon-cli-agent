# DAEMON on Arch Linux

Run these commands from the repository root, in your normal desktop session.
Only the package installation needs sudo. Keep the checkout for uninstalling.
Use a current Python supported by the PySide6 wheels.

```bash
sudo pacman -S --needed python python-pytest bubblewrap uv desktop-file-utils libglvnd fontconfig wayland libxkbcommon-x11 xcb-util-cursor xcb-util-keysyms xcb-util-wm xcb-util-image xcb-util-renderutil
bash scripts/install-desktop.sh
export PATH="$HOME/.local/bin:$PATH"
daemon doctor
daemon-desktop
```

The installer creates a dedicated virtual environment under
`$XDG_DATA_HOME/daemon-agent-v1` (default `~/.local/share/daemon-agent-v1`).
It links both commands into `~/.local/bin` and adds **DAEMON** to the
applications menu. Add the PATH export to your shell profile if needed.
The installer refuses to overwrite existing files, including a previous
`daemon` link. Remove a prior installation using its original installer first.

The desktop and CLI use the same `~/.daemon` data. If you set `DAEMON_HOME`,
set it in your graphical session as well as your shell. Use `daemon auth add`
to connect a provider. The scripted demo needs no key. Check the reported
sandbox status before using shell tools. A failed bubblewrap probe disables
shell execution by default.

The sandbox uses the system Python under `/usr`. Python project verification
requires system `python-pytest` even when the DAEMON virtual environment
already has pytest. Check it with `/usr/bin/python3 -m pytest --version`.
The sandbox cannot see a virtual environment under your home directory.
Projects needing other dependencies must make them available in the sandbox.

For display troubleshooting run `QT_QPA_PLATFORM=wayland daemon-desktop`
in a Wayland session or `QT_QPA_PLATFORM=xcb daemon-desktop` on X11.

## Uninstall or update

Close both clients and run the following with the same HOME and XDG_DATA_HOME.

```bash
bash scripts/uninstall-desktop.sh
```

This removes the application directory, menu link and command links owned by
this installation. It leaves sessions, credentials, settings, project files,
and the shared uv cache untouched. To update, run the install command again
from the new checkout.

## Installation smoke test

Tested on Debian 13 x86-64 with a temporary HOME, the shared uv dependency
cache, Python 3.12 and PySide6 Essentials 6.12.1. The installed commands ran
outside the source tree. A second install refused to overwrite the first.
`desktop-file-validate` exited 0. The launch command was
`QT_QPA_PLATFORM=offscreen gio launch "$HOME/.local/share/applications/daemon-agent.desktop"`.
The process was alive after three seconds. A SIGTERM ended this isolated smoke
run. Running the uninstaller twice left no application prefix, command links
or desktop entry, and preserved a marker in the shared settings directory.

```text
daemon, version 1.0.0
23 checks: 15 ok, 2 warnings, 0 failures
    PID   RSS     ELAPSED COMMAND
  46094 110632      00:03 daemon-desktop
Removed DAEMON application files. Your config, credentials and sessions are preserved.
Uninstall checks passed
```

This checks desktop entry dispatch. Arch package resolution, visible menu
discovery and the two display backends on the target Dell remain unverified.
