# Main UI (MAIN_APP, 2026-11-27)

One window with a side menu. Every module's **own** UI is shown inside it, unchanged — the programs keep running as their own
processes; the main UI only hosts their windows (X11).

| Entry | UI | Started by |
|---|---|---|
| FPGA (v6 lanes, debug) | `fpga_ui` (PyQt6, `../fpga_ui/`) — manual debug / verification of the v6 FPGA: image, MON / DF, Start / Stop, threshold, gain, antennas, per-lane LO / BW / Channelizer or Bypass, link load, 4 x 4 gate, one-channel FFT / IQ, start proof + registers | opened by the main UI by itself (`autostart`); see `../fpga_ui/README.md` |
| MON + DF (core) | `mon_dashboard` (Qt5) — lanes, band lock, DF panel with **Request DF** | the core (`mon_supervisor --with-dashboard`); not stopped from here (its watchdog would restart it) |
| Drone (lane 0) | `rf_monitor_gui` (GLFW/ImGui) — the drone module itself | `run_all.sh` / Start (`modules/drone/run_drone.sh`) |
| Terrestrial (lane 1) | `terr_ui` (Qt5) console | opened by the main UI by itself (`autostart`) |
| Air-Maritime (lane 1) | `air_ui` (Qt5) console | opened by the main UI by itself (`autostart`) |
| Cellular / IMSI (lane 3) | `imsi_dashboard_qt` (Qt6) | `list_monitor` opens it (must run with `QT_QPA_PLATFORM=xcb`, as `run_all.sh` does) |
| GNSS | `gnss_desktop` (Qt6) | Start |
| AoA (AoA team UI) | `df_desktop` (Qt6), the AoA team's app unchanged (their simulation) | opened by the main UI by itself (`autostart`); built out of source from `AOA/original` into `AOA/df_desktop_build/` (own `config/` copy there, so *Save settings* never writes into `AOA/original`; original verified unchanged, 640 files) |

Run: `./run.sh [--select Terrestrial]` (or `../run_all.sh start` for the whole system). Entries, commands and window matching:
`config/main_ui.json` (no rebuild needed).

Per entry: a status dot (green = shown here, yellow = running in its own window / starting, grey = not running), **Start**,
**Stop** (SIGTERM to that UI, after a question), **Pop out / Embed** (own window / back in here).

How it works (`src/x11_windows.cpp`): the program's window is found by WM_CLASS / title, withdrawn from the window manager, put in
the X server's save-set, and reparented into one of our native widgets (inside a scroll area that honours the program's minimum
size; since 2026-12-04 the MON dashboard fits a 1080 screen and scrolls by itself only below its own minimum). **Closing the main UI (window, Ctrl-C or SIGTERM) gives every UI back to the desktop as a normal window; nothing is
killed. If the main UI crashes, the save-set makes the X server give the windows back as well.**

Window frames (2026-12-04): this GNOME draws frames in a separate X client ("mutter-x11-frames") whose frame windows carry a
WM_CLASS and the client's title; the window search looks through them (before, nothing with a match_class was found and the
drone's title-only match took its empty frame). Every UI must run under XWayland: `QT_QPA_PLATFORM=xcb` (the core starts the
MON dashboard with it; the terrestrial / air entries set it, as the main UI strips it for what it starts), and the drone's GLFW
needs `XDG_SESSION_TYPE=x11` with no `WAYLAND_DISPLAY` (`modules/drone/run_drone.sh`).

Keyboard + pop-out (2026-12-07, after "tabs stuck / cannot type / after pop-out cannot enter values"): on this GNOME
(Wayland + XWayland) giving the X input focus to an embedded (unmanaged) window made mutter drop the keyboard of the whole
XWayland session: no keys reached any embedded UI, and tab A -> B -> C -> A could leave the old page without input. Now the
main UI keeps the X focus itself and is the window manager's focused window; the embedded UI under the mouse (or clicked last)
is the **keyboard owner**: it gets XEmbed WINDOW_ACTIVATE + FOCUS_IN (Qt5 / Qt6 / GLFW then draw a cursor and accept keys) and
every key press / release is forwarded to it. Clicking the main UI's own widgets, changing page or popping out takes the
ownership back. Popups of an embedded UI (combo-box lists, menus) are raised above the main window. **Pop out** gives the window
back to the desktop and asks mutter to activate it (timestamp 0 = the server's current time; the click's own timestamp is older
than the focus change the release causes and mutter only showed a "... is ready" notice). `MAIN_UI_DEBUG=1 ./run.sh` prints
`[kbd]` / `[pop]` lines. Tested on a private headless GNOME Shell (real mutter, input through mutter's RemoteDesktop API):
typing in every embedded UI, tab A -> B -> C -> A then typing, combo popups, dialogs, pop out -> type -> Embed -> type.

Limits: X11 only (the desktop session is Wayland; all our UIs run through XWayland with `QT_QPA_PLATFORM=xcb`). A UI opened as a
native Wayland window cannot be embedded (its entry stays grey/yellow).

## Verified (2026-11-27, X310 running, all modules)
* MON dashboard, Drone, Terrestrial, Air-Maritime and IMSI dashboard embedded at once (X server: parent = main_ui).
* SIGTERM to the main UI: all 5 back on the desktop, viewable, in window-manager frames, all 5 programs still running; main UI started
  again: all 5 embedded again.
* AoA team UI built (3 % CPU) and embedded: 6 UIs in the main window, core overflows 0.
* Not yet: GNSS entry (not running), mouse/keyboard use by the user.
