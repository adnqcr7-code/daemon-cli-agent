# DAEMON on Arch Linux

Run these commands from the repository root, in your normal desktop session.
Only the package installation needs sudo. Keep the checkout for uninstalling.
Use a current Python supported by the PySide6 wheels.

```bash
sudo pacman -S --needed python uv desktop-file-utils libglvnd fontconfig wayland libxkbcommon-x11 xcb-util-cursor xcb-util-keysyms xcb-util-wm xcb-util-image xcb-util-renderutil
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
sandbox status before using shell tools. Install `bubblewrap` if the sandbox
is unavailable and retry `daemon doctor`.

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
