#!/bin/sh
# Link this plugin into KiCad's IPC plugin directory.
set -e
SRC="$(cd "$(dirname "$0")" && pwd)"
DEST="$HOME/Documents/KiCad/10.0/plugins/led-pattern-placer"
mkdir -p "$(dirname "$DEST")"
ln -sfn "$SRC" "$DEST"
echo "Linked $DEST -> $SRC"
echo "Restart the PCB editor, or use Preferences > Plugins > Reload, to pick it up."
