// X11 helpers for the main UI: find other programs' top-level windows, take them into our window and give them back.
// Everything goes through Qt's own xcb connection (QNativeInterface::QX11Application), so the save-set below belongs to the
// connection that owns our windows: if the main UI ever dies, the X server gives the embedded windows back to the desktop
// instead of destroying them with ours (that is what the save-set is for). Errors come back in the replies (checked xcb calls),
// so a window that has just been closed can never terminate us.
#pragma once
#include <QSize>
#include <QString>
#include <QVector>

#include <cstdint>

namespace x11 {

struct Win {
    uint32_t id = 0;
    QString instance, cls, title;   // WM_CLASS (instance, class) and _NET_WM_NAME / WM_NAME
    uint32_t pid = 0;               // _NET_WM_PID (0 when the program does not set it)
    int w = 0, h = 0;
    bool viewable = false;
};

bool available();                                    // false when not running on X11 (then nothing can be embedded)
QVector<Win> top_level_windows();                    // client windows (with WM_CLASS) under the root, frames looked through
bool alive(uint32_t id);                             // the window still exists
void add_to_save_set(uint32_t id);
// take another program's top-level window into `host` (one of our native windows): unmap it so the window manager lets it go
// (it puts it back under the root, waited for up to 1.5 s), save-set, reparent into host at 0,0, map
bool take(uint32_t id, uint32_t host);
void resize(uint32_t id, int w, int h);              // inside its host, at 0,0
void release_to_desktop(uint32_t id, int x, int y);  // unmap, reparent to the root, map: the window manager frames it again
uint32_t input_focus();
// Keyboard for an embedded program (2026-12-07). Under GNOME (mutter + Xwayland) X focus must stay on OUR top-level window: when
// it was moved to an embedded window (not managed by the window manager) mutter dropped its own keyboard focus and NO key reached
// any X program (measured: X said focus = the embedded window, 0 KeyPress delivered to it). Instead the program is told it has the
// focus (XEmbed WINDOW_ACTIVATE + FOCUS_IN, which Qt 5 / 6 act on, plus a synthetic FocusIn for others, e.g. GLFW), and every key
// event that reaches our window is sent on to it (keys typed with the pointer over it go there directly: X delivers a key to the
// window under the pointer when that is inside the focus window).
void tell_focus(uint32_t id, bool in, uint32_t time);
bool forward_key(const void* xcb_key_event, uint32_t id);   // true when sent
uint32_t time_of(const void* xcb_event);
// ask the window manager to raise + focus a top-level window (_NET_ACTIVE_WINDOW from a pager, with the time of the user's click:
// mutter's focus-stealing prevention otherwise leaves a popped-out window BEHIND ours and only shows "... is ready")
void activate(uint32_t id, uint32_t time);
bool framed(uint32_t id);
// Popups of an embedded program (drop-down lists, menus, tooltips) are override-redirect windows under the root. Their program's
// top-level is inside ours, so the window manager stacked them BELOW our window: invisible, but holding the mouse grab (a click
// anywhere only closed the hidden list, "the UI is stuck"). watch_root() reports maps under the root to our event filter;
// owner_base() is the X client a window belongs to (resource-id base); raise() puts a window on top.
void watch_root();
bool mapped_override(const void* xcb_event, uint32_t* id);   // a MapNotify of an override-redirect window under the root
uint32_t owner_base(uint32_t id);
void raise(uint32_t id);                                   // the window manager has taken it (its parent is no longer the root)                    // server time of a key / button / motion / crossing / property event, 0 if none
uint32_t parent_of(uint32_t id);
QSize min_size(uint32_t id);                         // the program's minimum size (WM_NORMAL_HINTS), 0x0 if none
void flush();

}  // namespace x11
