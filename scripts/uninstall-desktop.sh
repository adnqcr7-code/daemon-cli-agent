#!/usr/bin/env bash
# Preserve the shared vault, sessions and project files.
set -euo pipefail
data=${XDG_DATA_HOME:-"$HOME/.local/share"}
prefix="$data/daemon-agent-v1"
if [[ ! -e $prefix && ! -L $prefix ]]; then
    exit 0
fi
if [[ -L $prefix || ! -f $prefix/.installer || -L $prefix/.installer ||
      $(<"$prefix/.installer") != daemon-agent-v1 ]]; then
    printf 'Refusing to uninstall unrecognized directory %s\n' "$prefix" >&2
    exit 1
fi
unlink_owned() {
    if [[ -L $1 && $(readlink -- "$1") == "$2" ]]; then
        unlink -- "$1"
    fi
}
for name in daemon daemon-desktop; do
    unlink_owned "$HOME/.local/bin/$name" "$prefix/venv/bin/$name"
done
unlink_owned "$data/applications/daemon-agent.desktop" "$prefix/daemon-agent.desktop"
rm -rf -- "$prefix"
echo 'Removed DAEMON application files. Your config, credentials and sessions are preserved.'
