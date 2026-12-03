#!/usr/bin/env bash
# Installs what the Quest app needs on a Mac: Godot (editor + Android export templates) and the
# GodotVR OpenXR vendors addon (copied into quest-app/addons, which is git-ignored).
# Downloads go to ~/.local/share/gerdoo-tools; nothing is downloaded into the repo itself.
set -euo pipefail
GODOT=4.7.2
VENDORS=5.2.0
T="$HOME/.local/share/gerdoo-tools"
GD="$HOME/Library/Application Support/Godot"
HERE="$(cd "$(dirname "$0")/.." && pwd)"
mkdir -p "$T/godot-$GODOT" "$T/godot-templates-$GODOT" "$T/openxr-vendors-$VENDORS"
rel=https://github.com/godotengine/godot/releases/download/$GODOT-stable
[ -x "$T/godot-$GODOT/Godot.app/Contents/MacOS/Godot" ] || {
  curl -fL -o "$T/godot-$GODOT/godot.zip" "$rel/Godot_v$GODOT-stable_macos.universal.zip"
  (cd "$T/godot-$GODOT" && unzip -q -o godot.zip)
}
[ -d "$GD/export_templates/$GODOT.stable" ] || {
  curl -fL -o "$T/godot-templates-$GODOT/templates.tpz" "$rel/Godot_v$GODOT-stable_export_templates.tpz"
  mkdir -p "$GD/export_templates" && (cd "$GD/export_templates" && unzip -q -o "$T/godot-templates-$GODOT/templates.tpz" && mv templates "$GODOT.stable")
}
[ -d "$HERE/quest-app/addons/godotopenxrvendors" ] || {
  curl -fL -o "$T/openxr-vendors-$VENDORS/addon.zip" \
    "https://github.com/GodotVR/godot_openxr_vendors/releases/download/$VENDORS-stable/godotopenxrvendorsaddon.zip"
  (cd "$T/openxr-vendors-$VENDORS" && unzip -q -o addon.zip)
  mkdir -p "$HERE/quest-app/addons" && cp -R "$T/openxr-vendors-$VENDORS/asset/addons/godotopenxrvendors" "$HERE/quest-app/addons/"
}
echo "Godot: $T/godot-$GODOT/Godot.app/Contents/MacOS/Godot"
echo "Set Editor Settings > Export > Android > Java SDK Path to a JDK 17 (e.g. /opt/homebrew/opt/openjdk@17/libexec/openjdk.jdk/Contents/Home)."
