#!/usr/bin/env bash
# v6 FPGA operator UI (debug / verification). System python3 (PyQt6 + pyzmq + numpy), X11 so the main UI can embed it.
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
unset LD_LIBRARY_PATH QT_PLUGIN_PATH                 # the main UI's private Qt6 settings must not reach PyQt6's own Qt
export QT_QPA_PLATFORM=xcb RESOURCE_NAME=fpga_ui
exec /usr/bin/python3 "$HERE/fpga_ui.py" "$@"
