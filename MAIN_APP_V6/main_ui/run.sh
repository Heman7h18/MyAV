#!/usr/bin/env bash
# Main UI: one window with a side menu; every module's own UI is shown inside it, unchanged.
#   ./run.sh [--select NAME]      (NAME: part of an entry name, e.g. Terrestrial)
# Uses this PC's private Qt6 (as the IMSI dashboard); set QT6_ROOT for another one. Always X11 (xcb): embedding needs it.
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
QT6_ROOT="${QT6_ROOT:-$HOME/Downloads/tutorials/cpp_ui_devroot6/prefix/usr}"
export MAIN_UI_QT6_ROOT="$QT6_ROOT"
export MAIN_UI_PARENT_LD_LIBRARY_PATH="${LD_LIBRARY_PATH:-}"     # what module UIs get back (main_ui strips its Qt6 settings)
export LD_LIBRARY_PATH="$QT6_ROOT/lib/x86_64-linux-gnu${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export QT_PLUGIN_PATH="$QT6_ROOT/lib/x86_64-linux-gnu/qt6/plugins"
export QT_QPA_PLATFORM=xcb
export DISPLAY="${DISPLAY:-:0}"
exec "$HERE/build/main_ui" --config "$HERE/config/main_ui.json" "$@"
