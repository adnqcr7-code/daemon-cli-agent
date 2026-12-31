#!/usr/bin/env bash
# User-local install from this checkout. Never replace an existing executable.
set -euo pipefail
umask 022
cd -- "$(dirname -- "$0")/.."
data=${XDG_DATA_HOME:-"$HOME/.local/share"}
prefix="$data/daemon-agent-v1"
bin="$HOME/.local/bin"
menu="$data/applications/daemon-agent.desktop"
# Exec is a desktop entry field with its own quoting and field codes.
if [[ ! $prefix =~ ^/[a-zA-Z0-9_./[:blank:]+-]+$ ]]; then
    echo 'Use an absolute XDG_DATA_HOME containing only letters, numbers, spaces, . / _ + or -' >&2
    exit 1
fi
for file in "$prefix" "$bin/daemon" "$bin/daemon-desktop" "$menu"; do
    if [[ -e $file || -L $file ]]; then
        printf 'Refusing to overwrite %s\n' "$file" >&2
        exit 1
    fi
done
mkdir -p -- "$bin" "$data/applications"
mkdir -- "$prefix"
printf 'daemon-agent-v1\n' > "$prefix/.installer"
trap 'bash scripts/uninstall-desktop.sh' EXIT
uv venv --python python3 "$prefix/venv"
# Stage a clean package tree so stale build/ files cannot enter the wheel.
mkdir -- "$prefix/source"
cp -R -- daemon pyproject.toml README.md LICENSE "$prefix/source/"
(cd -- "$prefix/source" && uv pip install --python "$prefix/venv/bin/python" '.[desktop]')
rm -rf -- "$prefix/source"
"$prefix/venv/bin/python" -I -c 'from daemon.desktop import main; assert callable(main)'
install -m 644 assets/fork-frames/base-00.png "$prefix/fork.png"
cat > "$prefix/daemon-agent.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=DAEMON
Comment=Open the DAEMON coding agent
Exec="$prefix/venv/bin/daemon-desktop"
Icon=$prefix/fork.png
Terminal=false
Categories=Development;
EOF
desktop-file-validate "$prefix/daemon-agent.desktop"
for name in daemon daemon-desktop; do
    ln -sT -- "$prefix/venv/bin/$name" "$bin/$name"
done
ln -sT -- "$prefix/daemon-agent.desktop" "$menu"
trap - EXIT
printf 'Installed DAEMON. Run %s/daemon-desktop or select DAEMON in the application menu.\n' "$bin"
