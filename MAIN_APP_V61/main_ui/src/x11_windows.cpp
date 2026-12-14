#include "x11_windows.hpp"

#include <QGuiApplication>
#include <QtGui/qguiapplication_platform.h>

#include <xcb/xcb.h>

#include <QThread>

#include <cstdlib>
#include <cstring>
#include <deque>

namespace x11 {
namespace {

xcb_connection_t* conn() {
    auto* x = qGuiApp ? qGuiApp->nativeInterface<QNativeInterface::QX11Application>() : nullptr;
    return x ? x->connection() : nullptr;
}

xcb_window_t root_of(xcb_connection_t* c) {
    return xcb_setup_roots_iterator(xcb_get_setup(c)).data->root;
}

xcb_atom_t atom(xcb_connection_t* c, const char* name) {
    xcb_intern_atom_reply_t* r = xcb_intern_atom_reply(c, xcb_intern_atom(c, 0, (uint16_t)std::strlen(name), name), nullptr);
    if (!r) return XCB_ATOM_NONE;
    xcb_atom_t a = r->atom;
    std::free(r);
    return a;
}

QByteArray prop(xcb_connection_t* c, xcb_window_t w, xcb_atom_t p, xcb_atom_t type) {
    xcb_get_property_reply_t* r = xcb_get_property_reply(c, xcb_get_property(c, 0, w, p, type, 0, 1024), nullptr);
    if (!r) return {};
    QByteArray out((const char*)xcb_get_property_value(r), xcb_get_property_value_length(r));
    std::free(r);
    return out;
}

}  // namespace

bool available() { return conn() != nullptr; }

QVector<Win> top_level_windows() {
    QVector<Win> out;
    xcb_connection_t* c = conn();
    if (!c) return out;
    static const xcb_atom_t net_name = atom(c, "_NET_WM_NAME"), utf8 = atom(c, "UTF8_STRING"), net_pid = atom(c, "_NET_WM_PID");
    // breadth-first from the root; a window WITH a WM_CLASS is a client window (its own children are its business);
    // windows without one (window-manager frames, XWayland containers) are looked through
    std::deque<std::pair<xcb_window_t, int>> todo{{root_of(c), 0}};
    while (!todo.empty()) {
        auto [w, depth] = todo.front();
        todo.pop_front();
        xcb_query_tree_reply_t* t = xcb_query_tree_reply(c, xcb_query_tree(c, w), nullptr);
        if (!t) continue;
        const xcb_window_t* kids = xcb_query_tree_children(t);
        const int n = xcb_query_tree_children_length(t);
        for (int i = 0; i < n; ++i) {
            const xcb_window_t k = kids[i];
            const QByteArray wc = prop(c, k, XCB_ATOM_WM_CLASS, XCB_ATOM_STRING);
            // 2026-12-04: GNOME's mutter draws window frames in a separate X client ("mutter-x11-frames"); its frame windows
            // HAVE a WM_CLASS and carry the client's title. Taken as clients they hid every real window inside them (nothing
            // with a match_class was found) and a title-only match took the empty frame (the drone UI: a 200 x 150 frame).
            if (wc.isEmpty() || wc.startsWith("mutter-x11-frames")) {
                if (depth < 3) todo.push_back({k, depth + 1});
                continue;
            }
            Win win;
            win.id = k;
            const int z = wc.indexOf('\0');
            win.instance = QString::fromLocal8Bit(wc.left(z < 0 ? wc.size() : z));
            if (z >= 0) win.cls = QString::fromLocal8Bit(wc.mid(z + 1)).section(QChar('\0'), 0, 0);
            QByteArray nm = prop(c, k, net_name, utf8);
            win.title = nm.isEmpty() ? QString::fromLocal8Bit(prop(c, k, XCB_ATOM_WM_NAME, XCB_ATOM_STRING)) : QString::fromUtf8(nm);
            const QByteArray pid = prop(c, k, net_pid, XCB_ATOM_CARDINAL);
            if (pid.size() >= 4) std::memcpy(&win.pid, pid.constData(), 4);
            if (auto* a = xcb_get_window_attributes_reply(c, xcb_get_window_attributes(c, k), nullptr)) {
                win.viewable = a->map_state == XCB_MAP_STATE_VIEWABLE;
                std::free(a);
            }
            if (auto* g = xcb_get_geometry_reply(c, xcb_get_geometry(c, k), nullptr)) {
                win.w = g->width;
                win.h = g->height;
                std::free(g);
            }
            out.push_back(win);
        }
        std::free(t);
    }
    return out;
}

bool alive(uint32_t id) {
    xcb_connection_t* c = conn();
    if (!c) return false;
    xcb_get_window_attributes_reply_t* a = xcb_get_window_attributes_reply(c, xcb_get_window_attributes(c, id), nullptr);
    if (!a) return false;
    std::free(a);
    return true;
}

void add_to_save_set(uint32_t id) {
    if (xcb_connection_t* c = conn()) {
        xcb_change_save_set(c, XCB_SET_MODE_INSERT, id);
        xcb_flush(c);
    }
}

uint32_t parent_of(uint32_t id) {
    xcb_connection_t* c = conn();
    if (!c) return 0;
    xcb_query_tree_reply_t* t = xcb_query_tree_reply(c, xcb_query_tree(c, id), nullptr);
    if (!t) return 0;
    const uint32_t p = t->parent;
    std::free(t);
    return p;
}

QSize min_size(uint32_t id) {
    xcb_connection_t* c = conn();
    if (!c) return {};
    const QByteArray h = prop(c, id, XCB_ATOM_WM_NORMAL_HINTS, XCB_ATOM_WM_SIZE_HINTS);
    if (h.size() < 7 * 4) return {};
    uint32_t v[7];
    std::memcpy(v, h.constData(), sizeof v);           // flags, x, y, width, height, min_width, min_height
    if (!(v[0] & 16u)) return {};                      // PMinSize
    return QSize((int)v[5], (int)v[6]);
}

bool take(uint32_t id, uint32_t host) {
    xcb_connection_t* c = conn();
    if (!c || !alive(id)) return false;
    const xcb_window_t root = root_of(c);
    xcb_unmap_window(c, id);                          // withdraw it: the window manager unframes it (puts it back under the root)
    xcb_flush(c);
    for (int i = 0; i < 75 && parent_of(id) != root; ++i) QThread::msleep(20);
    if (!alive(id)) return false;
    xcb_change_save_set(c, XCB_SET_MODE_INSERT, id);  // if we die, X gives it back to the desktop instead of destroying it
    xcb_reparent_window(c, id, host, 0, 0);
    xcb_map_window(c, id);                            // its parent is ours now: no window manager in between
    xcb_flush(c);
    return true;
}

void resize(uint32_t id, int w, int h) {
    xcb_connection_t* c = conn();
    if (!c || w <= 0 || h <= 0) return;
    const uint32_t v[4] = {0, 0, (uint32_t)w, (uint32_t)h};
    xcb_configure_window(c, id, XCB_CONFIG_WINDOW_X | XCB_CONFIG_WINDOW_Y | XCB_CONFIG_WINDOW_WIDTH | XCB_CONFIG_WINDOW_HEIGHT, v);
    xcb_flush(c);
}

uint32_t input_focus() {
    xcb_connection_t* c = conn();
    if (!c) return 0;
    xcb_get_input_focus_reply_t* r = xcb_get_input_focus_reply(c, xcb_get_input_focus(c), nullptr);
    if (!r) return 0;
    const uint32_t f = r->focus;
    std::free(r);
    return f;
}

void set_input_focus(uint32_t id) {
    if (xcb_connection_t* c = conn()) {
        xcb_set_input_focus(c, XCB_INPUT_FOCUS_PARENT, id, XCB_CURRENT_TIME);
        xcb_flush(c);
    }
}

void tell_focus(uint32_t id, bool in, uint32_t time) {
    xcb_connection_t* c = conn();
    if (!c || !alive(id)) return;
    static const xcb_atom_t xembed = atom(c, "_XEMBED");
    enum { XEMBED_WINDOW_ACTIVATE = 1, XEMBED_WINDOW_DEACTIVATE = 2, XEMBED_FOCUS_IN = 4, XEMBED_FOCUS_OUT = 5 };
    auto send_xembed = [&](uint32_t msg) {
        xcb_client_message_event_t ev;
        std::memset(&ev, 0, sizeof ev);
        ev.response_type = XCB_CLIENT_MESSAGE;
        ev.format = 32;
        ev.window = id;
        ev.type = xembed;
        ev.data.data32[0] = time;
        ev.data.data32[1] = msg;
        ev.data.data32[2] = 0;                        // XEMBED_FOCUS_CURRENT: keep the program's own focused widget
        xcb_send_event(c, 0, id, XCB_EVENT_MASK_NO_EVENT, (const char*)&ev);
    };
    if (in) { send_xembed(XEMBED_WINDOW_ACTIVATE); send_xembed(XEMBED_FOCUS_IN); }
    else { send_xembed(XEMBED_FOCUS_OUT); send_xembed(XEMBED_WINDOW_DEACTIVATE); }
    xcb_focus_in_event_t f;                           // for programs without XEmbed support (the drone UI is GLFW)
    std::memset(&f, 0, sizeof f);
    f.response_type = in ? XCB_FOCUS_IN : XCB_FOCUS_OUT;
    f.detail = XCB_NOTIFY_DETAIL_NONLINEAR;
    f.event = id;
    f.mode = XCB_NOTIFY_MODE_NORMAL;
    xcb_send_event(c, 0, id, XCB_EVENT_MASK_FOCUS_CHANGE, (const char*)&f);
    xcb_flush(c);
}

bool forward_key(const void* e, uint32_t id) {
    xcb_connection_t* c = conn();
    if (!c || !id) return false;
    xcb_key_press_event_t k;
    std::memcpy(&k, e, sizeof k);
    const uint8_t type = k.response_type & 0x7f;
    k.response_type = type;
    k.event = id;
    k.child = XCB_NONE;
    k.event_x = k.event_y = 0;
    k.same_screen = 1;
    xcb_send_event(c, 0, id, type == XCB_KEY_PRESS ? XCB_EVENT_MASK_KEY_PRESS : XCB_EVENT_MASK_KEY_RELEASE, (const char*)&k);
    xcb_flush(c);
    return true;
}

void activate(uint32_t id, uint32_t time) {
    xcb_connection_t* c = conn();
    if (!c || !alive(id)) return;
    static const xcb_atom_t net_active = atom(c, "_NET_ACTIVE_WINDOW");
    xcb_client_message_event_t ev;
    std::memset(&ev, 0, sizeof ev);
    ev.response_type = XCB_CLIENT_MESSAGE;
    ev.format = 32;
    ev.window = id;
    ev.type = net_active;
    ev.data.data32[0] = 2;                                  // source: pager (= a user's request)
    ev.data.data32[1] = time;
    xcb_send_event(c, 0, root_of(c), XCB_EVENT_MASK_SUBSTRUCTURE_REDIRECT | XCB_EVENT_MASK_SUBSTRUCTURE_NOTIFY, (const char*)&ev);
    xcb_flush(c);
}

void watch_root() {
    xcb_connection_t* c = conn();
    if (!c) return;
    const xcb_window_t r = root_of(c);
    xcb_get_window_attributes_reply_t* a = xcb_get_window_attributes_reply(c, xcb_get_window_attributes(c, r), nullptr);
    if (!a) return;
    const uint32_t mask = a->your_event_mask | XCB_EVENT_MASK_SUBSTRUCTURE_NOTIFY;   // keep what Qt already selected on the root
    std::free(a);
    xcb_change_window_attributes(c, r, XCB_CW_EVENT_MASK, &mask);
    xcb_flush(c);
}

bool mapped_override(const void* e, uint32_t* id) {
    const auto* m = (const xcb_map_notify_event_t*)e;
    if ((m->response_type & 0x7f) != XCB_MAP_NOTIFY || !m->override_redirect) return false;
    xcb_connection_t* c = conn();
    if (!c || m->event != root_of(c)) return false;
    *id = m->window;
    return true;
}

uint32_t owner_base(uint32_t id) {
    const xcb_setup_t* s = conn() ? xcb_get_setup(conn()) : nullptr;
    return s ? (id & ~s->resource_id_mask) : 0;
}

void raise(uint32_t id) {
    xcb_connection_t* c = conn();
    if (!c) return;
    const uint32_t v = XCB_STACK_MODE_ABOVE;
    xcb_configure_window(c, id, XCB_CONFIG_WINDOW_STACK_MODE, &v);
    xcb_flush(c);
}

bool framed(uint32_t id) {
    xcb_connection_t* c = conn();
    if (!c) return false;
    const uint32_t p = parent_of(id);
    return p && p != root_of(c);
}

uint32_t time_of(const void* e) {
    const uint8_t t = *(const uint8_t*)e & 0x7f;
    switch (t) {
    case XCB_KEY_PRESS: case XCB_KEY_RELEASE: case XCB_BUTTON_PRESS: case XCB_BUTTON_RELEASE: case XCB_MOTION_NOTIFY:
    case XCB_ENTER_NOTIFY: case XCB_LEAVE_NOTIFY:
        return ((const xcb_key_press_event_t*)e)->time;
    case XCB_PROPERTY_NOTIFY:
        return ((const xcb_property_notify_event_t*)e)->time;
    default:
        return 0;
    }
}

void release_to_desktop(uint32_t id, int x, int y) {
    xcb_connection_t* c = conn();
    if (!c || !alive(id)) return;
    xcb_unmap_window(c, id);
    xcb_reparent_window(c, id, root_of(c), (int16_t)x, (int16_t)y);
    xcb_change_save_set(c, XCB_SET_MODE_DELETE, id);
    xcb_map_window(c, id);
    xcb_flush(c);
}

void flush() {
    if (xcb_connection_t* c = conn()) xcb_flush(c);
}

}  // namespace x11
