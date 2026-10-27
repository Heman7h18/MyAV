#!/usr/bin/env python3
"""
Dual/Multi-Monitor Display Control Widget
Provides individual and synchronized sliders for Brightness, Contrast, and Backlight/Black-Level
using hardware DDC/CI communication via ddcutil.
"""

import sys
import os
import re
import time
import subprocess
from queue import Queue
from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QSlider, QPushButton, QFrame, QCheckBox, QScrollArea,
    QSystemTrayIcon, QMenu, QToolButton, QGraphicsDropShadowEffect
)
from PyQt6.QtCore import Qt, QThread, pyqtSignal, QTimer, QSize
from PyQt6.QtGui import QIcon, QColor, QFont, QPainter, QPixmap, QPen, QBrush, QAction


class DDCWorker(QThread):
    """
    Background worker that executes DDC/CI commands asynchronously
    without blocking the GUI thread. Uses request coalescing to prevent
    I2C bus choking while dragging sliders.
    """
    status_changed = pyqtSignal(str, bool)  # message, is_active
    value_applied = pyqtSignal(int, int, int)  # display_id, vcp_code, value

    def __init__(self):
        super().__init__()
        self._queue = Queue()
        self._pending = {}  # (display_id, vcp_code) -> value (coalesces rapid slider events)
        self._running = True

    def queue_set(self, display_id: int, vcp_code: int, value: int):
        self._pending[(display_id, vcp_code)] = value

    def stop(self):
        self._running = False
        self.wait(1000)

    def run(self):
        while self._running:
            if not self._pending:
                time.sleep(0.04)
                continue

            # Pop one pending request
            try:
                (disp_id, vcp), val = self._pending.popitem()
            except KeyError:
                continue

            self.status_changed.emit(f"Applying to Disp {disp_id}...", True)
            try:
                cmd = [
                    "ddcutil", "setvcp", hex(vcp), str(val),
                    "--display", str(disp_id),
                    "--noverify", "--sleep-multiplier", ".25"
                ]
                subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=4)
                self.value_applied.emit(disp_id, vcp, val)
            except Exception as e:
                pass
            finally:
                if not self._pending:
                    self.status_changed.emit("Synced", False)


def detect_displays():
    """Detect all attached monitors via ddcutil detect and retrieve initial values."""
    displays = []
    try:
        out = subprocess.check_output(["ddcutil", "detect"], text=True, timeout=10)
        current = None
        for line in out.splitlines():
            line_str = line.strip()
            if line_str.startswith("Display "):
                if current:
                    displays.append(current)
                m = re.search(r"Display\s+(\d+)", line_str)
                current = {
                    "id": int(m.group(1)) if m else len(displays) + 1,
                    "model": "Generic Monitor",
                    "bus": "",
                    "connector": "",
                    "brightness": 50,
                    "contrast": 50,
                    "backlight": 50,
                    "backlight_vcp": 0x6C
                }
            elif current is not None:
                if line_str.startswith("I2C bus:"):
                    current["bus"] = line_str.split(":", 1)[1].strip()
                elif line_str.startswith("Model:"):
                    current["model"] = line_str.split(":", 1)[1].strip()
                elif line_str.startswith("DRM_connector:"):
                    current["connector"] = line_str.split(":", 1)[1].strip()
        if current:
            displays.append(current)
    except Exception:
        pass

    # Read current VCP values
    for d in displays:
        disp_id = d["id"]
        # Brightness (0x10)
        try:
            out = subprocess.check_output(
                ["ddcutil", "getvcp", "10", "--display", str(disp_id), "--terse"],
                text=True, timeout=4
            ).strip()
            parts = out.split()
            if len(parts) >= 4 and parts[0] == "VCP":
                d["brightness"] = int(parts[3])
        except Exception:
            pass

        # Contrast (0x12)
        try:
            out = subprocess.check_output(
                ["ddcutil", "getvcp", "12", "--display", str(disp_id), "--terse"],
                text=True, timeout=4
            ).strip()
            parts = out.split()
            if len(parts) >= 4 and parts[0] == "VCP":
                d["contrast"] = int(parts[3])
        except Exception:
            pass

        # Backlight / Black Level (check 0x13 then 0x6C)
        b_val = None
        for vcp_code in (0x13, 0x6C):
            try:
                out = subprocess.check_output(
                    ["ddcutil", "getvcp", hex(vcp_code), "--display", str(disp_id), "--terse"],
                    text=True, timeout=4
                ).strip()
                parts = out.split()
                if len(parts) >= 4 and parts[0] == "VCP":
                    curr, max_val = int(parts[3]), int(parts[4])
                    if max_val > 100:
                        b_val = int((curr / max_val) * 100)
                    else:
                        b_val = curr
                    d["backlight_vcp"] = vcp_code
                    break
            except Exception:
                continue
        if b_val is not None:
            d["backlight"] = b_val

    return displays


class MonitorCard(QFrame):
    """Card widget representing a single physical screen with dedicated sliders."""

    def __init__(self, display_info: dict, worker: DDCWorker, parent_window):
        super().__init__()
        self.disp = display_info
        self.worker = worker
        self.parent_window = parent_window

        self.setObjectName("MonitorCard")
        self.setStyleSheet("""
            QFrame#MonitorCard {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #1a2234, stop:1 #131a29);
                border: 1px solid #2d3b55;
                border-radius: 14px;
            }
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(14)

        # Header: Icon + Title + Port Tag
        header_layout = QHBoxLayout()
        header_layout.setSpacing(10)

        # Monitor Icon Badge
        icon_badge = QLabel("🖥️")
        icon_badge.setStyleSheet("font-size: 20px;")
        header_layout.addWidget(icon_badge)

        info_vbox = QVBoxLayout()
        info_vbox.setSpacing(2)
        model_name = self.disp.get("model", f"Display {self.disp['id']}")
        title = QLabel(model_name)
        title.setStyleSheet("font-size: 15px; font-weight: 700; color: #f8fafc;")

        port_str = self.disp.get("connector", f"Display {self.disp['id']}").replace("card1-", "")
        bus_str = self.disp.get("bus", "")
        sub = QLabel(f"Port: {port_str} • I2C: {bus_str}")
        sub.setStyleSheet("font-size: 11px; color: #94a3b8;")
        info_vbox.addWidget(title)
        info_vbox.addWidget(sub)
        header_layout.addLayout(info_vbox)

        header_layout.addStretch()

        # Display Number Pill
        num_pill = QLabel(f"#{self.disp['id']}")
        num_pill.setStyleSheet("""
            background: #2563eb;
            color: #ffffff;
            font-size: 12px;
            font-weight: 700;
            padding: 3px 8px;
            border-radius: 8px;
        """)
        header_layout.addWidget(num_pill)
        layout.addLayout(header_layout)

        # Divider
        divider = QFrame()
        divider.setFrameShape(QFrame.Shape.HLine)
        divider.setStyleSheet("background: #2d3b55; max-height: 1px;")
        layout.addWidget(divider)

        # 1. Brightness Slider Row
        self.b_slider, self.b_val_label = self._create_slider_row(
            layout, "🔆 Brightness", "#38bdf8", self.disp.get("brightness", 50),
            on_change=lambda val: self._on_slider_changed("brightness", 0x10, val)
        )

        # 2. Contrast Slider Row
        self.c_slider, self.c_val_label = self._create_slider_row(
            layout, "🌗 Contrast", "#a855f7", self.disp.get("contrast", 50),
            on_change=lambda val: self._on_slider_changed("contrast", 0x12, val)
        )

        # 3. Backlight / Black Level Row
        self.bl_slider, self.bl_val_label = self._create_slider_row(
            layout, "💡 Backlight / Black Level", "#f59e0b", self.disp.get("backlight", 50),
            on_change=lambda val: self._on_slider_changed("backlight", self.disp.get("backlight_vcp", 0x6C), val)
        )

    def _create_slider_row(self, parent_layout, label_text: str, accent_color: str, initial_val: int, on_change):
        row_vbox = QVBoxLayout()
        row_vbox.setSpacing(6)

        # Label + Value readout + Step buttons
        top_hbox = QHBoxLayout()
        top_hbox.setSpacing(6)

        lbl = QLabel(label_text)
        lbl.setStyleSheet("font-size: 13px; font-weight: 600; color: #cbd5e1;")
        top_hbox.addWidget(lbl)
        top_hbox.addStretch()

        # Minus button
        btn_minus = QPushButton("−")
        btn_minus.setFixedSize(22, 22)
        btn_minus.setStyleSheet("""
            QPushButton {
                background: #1e293b;
                color: #94a3b8;
                border: 1px solid #334155;
                border-radius: 4px;
                font-weight: bold;
                font-size: 13px;
            }
            QPushButton:hover { background: #334155; color: #ffffff; }
        """)

        # Value Badge
        val_badge = QLabel(f"{initial_val}%")
        val_badge.setFixedWidth(44)
        val_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        val_badge.setStyleSheet(f"""
            background: #0f172a;
            color: {accent_color};
            font-size: 12px;
            font-weight: 700;
            padding: 2px 6px;
            border-radius: 6px;
            border: 1px solid #334155;
        """)

        # Plus button
        btn_plus = QPushButton("+")
        btn_plus.setFixedSize(22, 22)
        btn_plus.setStyleSheet("""
            QPushButton {
                background: #1e293b;
                color: #94a3b8;
                border: 1px solid #334155;
                border-radius: 4px;
                font-weight: bold;
                font-size: 13px;
            }
            QPushButton:hover { background: #334155; color: #ffffff; }
        """)

        top_hbox.addWidget(btn_minus)
        top_hbox.addWidget(val_badge)
        top_hbox.addWidget(btn_plus)
        row_vbox.addLayout(top_hbox)

        # Slider Widget
        slider = QSlider(Qt.Orientation.Horizontal)
        slider.setRange(0, 100)
        slider.setValue(initial_val)
        slider.setFixedHeight(22)
        slider.setStyleSheet(f"""
            QSlider::groove:horizontal {{
                background: #0f172a;
                height: 7px;
                border-radius: 3px;
                border: 1px solid #27354a;
            }}
            QSlider::sub-page:horizontal {{
                background: {accent_color};
                height: 7px;
                border-radius: 3px;
            }}
            QSlider::handle:horizontal {{
                background: #ffffff;
                border: 2px solid {accent_color};
                width: 17px;
                margin-top: -6px;
                margin-bottom: -6px;
                border-radius: 9px;
            }}
            QSlider::handle:horizontal:hover {{
                background: #e2e8f0;
                border: 2px solid #ffffff;
                box-shadow: 0 0 6px {accent_color};
            }}
        """)

        # Connect events
        slider.valueChanged.connect(lambda v: val_badge.setText(f"{v}%"))
        slider.valueChanged.connect(on_change)

        btn_minus.clicked.connect(lambda: slider.setValue(max(0, slider.value() - 5)))
        btn_plus.clicked.connect(lambda: slider.setValue(min(100, slider.value() + 5)))

        row_vbox.addWidget(slider)
        parent_layout.addLayout(row_vbox)
        return slider, val_badge

    def _on_slider_changed(self, kind: str, vcp: int, val: int):
        self.worker.queue_set(self.disp["id"], vcp, val)
        if self.parent_window.is_sync_enabled():
            self.parent_window.sync_other_monitors(self.disp["id"], kind, val)

    def set_slider_value(self, kind: str, val: int, emit_change: bool = False):
        if kind == "brightness":
            if not emit_change:
                self.b_slider.blockSignals(True)
            self.b_slider.setValue(val)
            self.b_val_label.setText(f"{val}%")
            if not emit_change:
                self.b_slider.blockSignals(False)
        elif kind == "contrast":
            if not emit_change:
                self.c_slider.blockSignals(True)
            self.c_slider.setValue(val)
            self.c_val_label.setText(f"{val}%")
            if not emit_change:
                self.c_slider.blockSignals(False)
        elif kind == "backlight":
            if not emit_change:
                self.bl_slider.blockSignals(True)
            self.bl_slider.setValue(val)
            self.bl_val_label.setText(f"{val}%")
            if not emit_change:
                self.bl_slider.blockSignals(False)


class DisplayControllerWidget(QMainWindow):
    """Main desktop floating controller window."""

    def __init__(self):
        super().__init__()
        self.setWindowTitle("Screen Brightness & Contrast Controller")
        self.setWindowIcon(QIcon(os.path.expanduser("~/.local/share/icons/display-controller.png")))
        self.setMinimumSize(420, 580)
        self.resize(460, 640)

        # Initialize background worker
        self.worker = DDCWorker()
        self.worker.status_changed.connect(self._on_worker_status)
        self.worker.start()

        # Detect displays
        self.displays = detect_displays()
        self.cards = []

        # Central container
        central = QWidget()
        central.setObjectName("CentralWidget")
        self.setCentralWidget(central)

        main_layout = QVBoxLayout(central)
        main_layout.setContentsMargins(18, 18, 18, 14)
        main_layout.setSpacing(14)

        # Top Bar: Title + Status Pill + Pin Button
        top_bar = QHBoxLayout()
        title_lbl = QLabel("Screen Control")
        title_lbl.setStyleSheet("font-size: 18px; font-weight: 800; color: #ffffff;")
        top_bar.addWidget(title_lbl)

        # Status indicator
        self.status_pill = QLabel("Ready")
        self.status_pill.setStyleSheet("""
            background: #10b98120;
            color: #34d399;
            border: 1px solid #10b98150;
            padding: 3px 10px;
            border-radius: 10px;
            font-size: 11px;
            font-weight: 600;
        """)
        top_bar.addWidget(self.status_pill)
        top_bar.addStretch()

        # Always on Top checkbox
        self.pin_btn = QCheckBox("Pin on Top")
        self.pin_btn.setStyleSheet("color: #94a3b8; font-size: 12px; font-weight: 500;")
        self.pin_btn.stateChanged.connect(self._toggle_pin)
        top_bar.addWidget(self.pin_btn)

        main_layout.addLayout(top_bar)

        # Presets Bar
        presets_box = QFrame()
        presets_box.setStyleSheet("""
            background: #131a29;
            border: 1px solid #25334d;
            border-radius: 10px;
            padding: 4px;
        """)
        preset_layout = QHBoxLayout(presets_box)
        preset_layout.setContentsMargins(8, 6, 8, 6)
        preset_layout.setSpacing(8)

        p_lbl = QLabel("Presets:")
        p_lbl.setStyleSheet("color: #64748b; font-size: 11px; font-weight: 700;")
        preset_layout.addWidget(p_lbl)

        # Night, Reading, Daylight presets
        btn_night = self._create_preset_btn("🌙 Night", lambda: self.apply_preset(15, 45, 30))
        btn_work = self._create_preset_btn("📖 Work", lambda: self.apply_preset(45, 60, 50))
        btn_day = self._create_preset_btn("☀️ Day", lambda: self.apply_preset(80, 70, 70))
        btn_max = self._create_preset_btn("⚡ Max", lambda: self.apply_preset(100, 75, 80))

        preset_layout.addWidget(btn_night)
        preset_layout.addWidget(btn_work)
        preset_layout.addWidget(btn_day)
        preset_layout.addWidget(btn_max)
        main_layout.addWidget(presets_box)

        # Sync toggle
        sync_layout = QHBoxLayout()
        self.sync_checkbox = QCheckBox("🔗 Synchronize All Monitors")
        self.sync_checkbox.setStyleSheet("""
            QCheckBox {
                color: #e2e8f0;
                font-size: 12px;
                font-weight: 600;
            }
            QCheckBox::indicator {
                width: 16px;
                height: 16px;
                border-radius: 4px;
                border: 1px solid #475569;
                background: #1e293b;
            }
            QCheckBox::indicator:checked {
                background: #2563eb;
                border-color: #3b82f6;
            }
        """)
        sync_layout.addWidget(self.sync_checkbox)
        sync_layout.addStretch()

        btn_refresh = QPushButton("🔄 Refresh")
        btn_refresh.setStyleSheet("""
            QPushButton {
                background: #1e293b;
                color: #94a3b8;
                border: 1px solid #334155;
                border-radius: 6px;
                padding: 4px 10px;
                font-size: 11px;
                font-weight: 600;
            }
            QPushButton:hover { background: #334155; color: #ffffff; }
        """)
        btn_refresh.clicked.connect(self._refresh_displays)
        sync_layout.addWidget(btn_refresh)
        main_layout.addLayout(sync_layout)

        # Scrollable Cards Area for Monitors
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setStyleSheet("background: transparent;")

        self.cards_container = QWidget()
        self.cards_layout = QVBoxLayout(self.cards_container)
        self.cards_layout.setContentsMargins(0, 0, 0, 0)
        self.cards_layout.setSpacing(14)

        self._populate_cards()

        scroll.setWidget(self.cards_container)
        main_layout.addWidget(scroll)

        # Global Theme
        self.setStyleSheet("""
            QMainWindow {
                background: #0b0f19;
            }
            QScrollBar:vertical {
                background: #0b0f19;
                width: 8px;
                margin: 0px;
                border-radius: 4px;
            }
            QScrollBar::handle:vertical {
                background: #25334d;
                min-height: 20px;
                border-radius: 4px;
            }
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
                height: 0px;
            }
        """)

        # System Tray setup
        self._setup_tray()

    def _create_preset_btn(self, text, callback):
        btn = QPushButton(text)
        btn.setStyleSheet("""
            QPushButton {
                background: #1e293b;
                color: #cbd5e1;
                border: 1px solid #334155;
                border-radius: 6px;
                padding: 4px 8px;
                font-size: 11px;
                font-weight: 600;
            }
            QPushButton:hover {
                background: #2563eb;
                color: #ffffff;
                border-color: #3b82f6;
            }
        """)
        btn.clicked.connect(callback)
        return btn

    def _populate_cards(self):
        # Clear existing
        for c in self.cards:
            c.deleteLater()
        self.cards = []

        if not self.displays:
            placeholder = QLabel("No DDC/CI compatible displays detected.\nEnsure monitors are powered on and i2c-dev module is active.")
            placeholder.setStyleSheet("color: #ef4444; font-size: 13px; padding: 20px; text-align: center;")
            placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.cards_layout.addWidget(placeholder)
            return

        for d in self.displays:
            card = MonitorCard(d, self.worker, self)
            self.cards.append(card)
            self.cards_layout.addWidget(card)

    def is_sync_enabled(self) -> bool:
        return self.sync_checkbox.isChecked()

    def sync_other_monitors(self, sender_id: int, kind: str, val: int):
        for card in self.cards:
            if card.disp["id"] != sender_id:
                card.set_slider_value(kind, val, emit_change=False)
                # Queue hardware update for other monitor
                if kind == "brightness":
                    vcp = 0x10
                elif kind == "contrast":
                    vcp = 0x12
                else:
                    vcp = card.disp.get("backlight_vcp", 0x6C)
                self.worker.queue_set(card.disp["id"], vcp, val)

    def apply_preset(self, brightness: int, contrast: int, backlight: int):
        for card in self.cards:
            card.set_slider_value("brightness", brightness, emit_change=True)
            card.set_slider_value("contrast", contrast, emit_change=True)
            card.set_slider_value("backlight", backlight, emit_change=True)

    def _toggle_pin(self, state):
        flag = Qt.WindowType.WindowStaysOnTopHint
        if state == 2:  # Checked
            self.setWindowFlags(self.windowFlags() | flag)
        else:
            self.setWindowFlags(self.windowFlags() & ~flag)
        self.show()

    def _on_worker_status(self, msg: str, is_active: bool):
        if is_active:
            self.status_pill.setText("⚙️ " + msg)
            self.status_pill.setStyleSheet("""
                background: #3b82f620;
                color: #60a5fa;
                border: 1px solid #3b82f650;
                padding: 3px 10px;
                border-radius: 10px;
                font-size: 11px;
                font-weight: 600;
            """)
        else:
            self.status_pill.setText("✓ " + msg)
            self.status_pill.setStyleSheet("""
                background: #10b98120;
                color: #34d399;
                border: 1px solid #10b98150;
                padding: 3px 10px;
                border-radius: 10px;
                font-size: 11px;
                font-weight: 600;
            """)

    def _refresh_displays(self):
        self.status_pill.setText("Scanning...")
        QTimer.singleShot(100, self._do_refresh)

    def _do_refresh(self):
        self.displays = detect_displays()
        self._populate_cards()
        self.status_pill.setText("Ready")

    def _setup_tray(self):
        self.tray = QSystemTrayIcon(self)
        # Create a simple icon
        pix = QPixmap(32, 32)
        pix.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pix)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setBrush(QBrush(QColor("#38bdf8")))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(4, 4, 24, 24)
        painter.setBrush(QBrush(QColor("#0f172a")))
        painter.drawEllipse(10, 10, 12, 12)
        painter.end()
        self.tray.setIcon(QIcon(pix))

        tray_menu = QMenu()
        show_action = QAction("Show Controller", self)
        show_action.triggered.connect(self.showNormal)
        tray_menu.addAction(show_action)

        tray_menu.addSeparator()
        preset_night = QAction("🌙 Night Preset", self)
        preset_night.triggered.connect(lambda: self.apply_preset(15, 45, 30))
        tray_menu.addAction(preset_night)

        preset_work = QAction("📖 Work Preset", self)
        preset_work.triggered.connect(lambda: self.apply_preset(45, 60, 50))
        tray_menu.addAction(preset_work)

        preset_day = QAction("☀️ Day Preset", self)
        preset_day.triggered.connect(lambda: self.apply_preset(80, 70, 70))
        tray_menu.addAction(preset_day)

        tray_menu.addSeparator()
        quit_action = QAction("Quit", self)
        quit_action.triggered.connect(QApplication.instance().quit)
        tray_menu.addAction(quit_action)

        self.tray.setContextMenu(tray_menu)
        self.tray.activated.connect(self._on_tray_activated)
        self.tray.show()

    def _on_tray_activated(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            if self.isVisible():
                self.hide()
            else:
                self.showNormal()
                self.activateWindow()

    def closeEvent(self, event):
        # Stop background worker on exit
        self.worker.stop()
        event.accept()


if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    widget = DisplayControllerWidget()
    widget.show()
    sys.exit(app.exec())
