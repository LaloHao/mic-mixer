#!/usr/bin/python3
"""Mic Mixer: controls the "Mic + Shared Audio" virtual microphone.

PipeWire creates the nodes from pipewire/60-mic-mixer.conf. This app only
changes, live, where they connect (pw-metadata target.object) and their
volumes (wpctl), so everything keeps working while the app is closed.
"""
import json
import subprocess
import sys
from pathlib import Path

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtWidgets import (
    QApplication, QButtonGroup, QCheckBox, QComboBox, QGroupBox, QHBoxLayout,
    QLabel, QListWidget, QListWidgetItem, QPushButton, QRadioButton, QSlider,
    QVBoxLayout, QWidget,
)

SHARED_SINK = "micmixer.shared"
VIRTUAL_MIC = "micmixer.mic"
MIC_IN = "micmixer.mic-in"      # captures the real microphone
MIC_OUT = "micmixer.mic-out"    # microphone's contribution to the mix
SHARE_IN = "micmixer.share-in"  # captures what is being shared
SHARE_OUT = "micmixer.share-out"
# PipeWire's own or system streams that make no sense to share
IGNORED_STREAMS = ("micmixer.", "speech-dispatcher")
SETTINGS = Path.home() / ".config" / "mic-mixer" / "settings.json"


def run(*args):
    return subprocess.run(args, capture_output=True, text=True).stdout


class PipeWire:
    """Snapshot of the PipeWire graph (pw-dump) with query helpers."""

    def __init__(self):
        self.objects = json.loads(run("pw-dump") or "[]")
        self.nodes = [o for o in self.objects if o.get("type") == "PipeWire:Interface:Node"]
        self.targets = {}  # node id -> target.object set through metadata
        self.default_sink = self.default_source = None
        for o in self.objects:
            if o.get("type") != "PipeWire:Interface:Metadata":
                continue
            if o.get("props", {}).get("metadata.name") != "default":
                continue
            for e in o.get("metadata") or []:
                value = e.get("value")
                if isinstance(value, dict):
                    value = value.get("name")
                if e.get("key") == "target.object":
                    self.targets[e["subject"]] = value
                elif e.get("key") == "default.audio.sink":
                    self.default_sink = value
                elif e.get("key") == "default.audio.source":
                    self.default_source = value

    @staticmethod
    def props(node):
        return node.get("info", {}).get("props", {})

    def by_name(self, name):
        return next((n for n in self.nodes if self.props(n).get("node.name") == name), None)

    def node_id(self, name):
        node = self.by_name(name)
        return node["id"] if node else None

    def physical_mics(self):
        return [n for n in self.nodes
                if self.props(n).get("media.class") == "Audio/Source"
                and not self.props(n).get("node.name", "").startswith("micmixer.")]

    def app_streams(self):
        return [n for n in self.nodes
                if self.props(n).get("media.class") == "Stream/Output/Audio"
                and not self.props(n).get("node.name", "").startswith(IGNORED_STREAMS)]

    def target_of(self, name):
        node = self.by_name(name)
        if node:
            return self.targets.get(node["id"]) or self.props(node).get("target.object")
        return None


def set_target(node_id, target):
    if target:
        run("pw-metadata", str(node_id), "target.object", target, "Spa:String:JSON")
    else:
        run("pw-metadata", "-d", str(node_id), "target.object")


def get_volume(node_id):
    """Returns (volume 0..1.5, muted)."""
    out = run("wpctl", "get-volume", str(node_id)).split()
    if len(out) < 2:
        return 1.0, False
    return float(out[1]), "[MUTED]" in out


def load_settings():
    try:
        return json.loads(SETTINGS.read_text())
    except (OSError, ValueError):
        return {}


def save_settings(settings):
    SETTINGS.parent.mkdir(parents=True, exist_ok=True)
    SETTINGS.write_text(json.dumps(settings, indent=2) + "\n")


def describe(props):
    return (props.get("application.name") or props.get("node.description")
            or props.get("media.name") or props.get("node.name", "?"))


class MicMixer(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Mic Mixer")
        self.setMinimumWidth(420)
        self.pw = PipeWire()
        self.settings = load_settings()
        layout = QVBoxLayout(self)

        hint = QLabel("In your call or recording app, pick <b>Mic + Shared Audio</b> "
                      "as the microphone.")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        # --- Microphone
        mic_box = QGroupBox("Microphone")
        mic_layout = QVBoxLayout(mic_box)
        self.mic_combo = QComboBox()
        self.mic_combo.activated.connect(self.on_mic_changed)
        mic_layout.addWidget(self.mic_combo)
        self.mic_slider, self.mic_mute = self.volume_row(mic_layout, MIC_OUT, "Mute microphone")
        layout.addWidget(mic_box)

        # --- Shared audio
        share_box = QGroupBox("Computer audio")
        share_layout = QVBoxLayout(share_box)
        self.only_apps = QRadioButton("Only the checked apps (recommended)")
        self.whole_system = QRadioButton("Whole system")
        self.mode = QButtonGroup(self)
        self.mode.addButton(self.only_apps)
        self.mode.addButton(self.whole_system)
        self.only_apps.toggled.connect(self.on_mode_changed)
        share_layout.addWidget(self.only_apps)
        share_layout.addWidget(self.whole_system)
        warning = QLabel("With “Whole system” the other people's voices are sent "
                         "back too, and they hear an echo.")
        warning.setWordWrap(True)
        warning.setStyleSheet("color: gray; font-size: small")
        share_layout.addWidget(warning)
        self.apps = QListWidget()
        self.apps.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.apps.itemChanged.connect(self.on_app_toggled)
        share_layout.addWidget(self.apps)
        self.share_slider, self.share_mute = self.volume_row(share_layout, SHARE_OUT, "Mute shared audio")
        layout.addWidget(share_box)

        self.default_button = QPushButton("Use as default microphone")
        self.default_button.clicked.connect(self.on_make_default)
        layout.addWidget(self.default_button)

        self.status = QLabel()
        self.status.setWordWrap(True)
        layout.addWidget(self.status)

        self.refresh()
        timer = QTimer(self)
        timer.timeout.connect(self.refresh)
        timer.start(2000)

    def volume_row(self, parent, node_name, mute_text):
        row = QHBoxLayout()
        slider = QSlider(Qt.Orientation.Horizontal)
        slider.setRange(0, 150)
        value = QLabel("100%")
        value.setMinimumWidth(40)
        slider.valueChanged.connect(lambda v: value.setText(f"{v}%"))
        slider.sliderReleased.connect(lambda: self.set_volume(node_name, slider.value()))
        row.addWidget(QLabel("Volume"))
        row.addWidget(slider)
        row.addWidget(value)
        parent.addLayout(row)
        mute = QCheckBox(mute_text)
        mute.clicked.connect(lambda checked: self.set_mute(node_name, checked))
        parent.addWidget(mute)
        return slider, mute

    # --- Actions

    def set_volume(self, node_name, percent):
        node_id = self.pw.node_id(node_name)
        if node_id is not None:
            run("wpctl", "set-volume", str(node_id), f"{percent / 100:.2f}")

    def set_mute(self, node_name, muted):
        node_id = self.pw.node_id(node_name)
        if node_id is not None:
            run("wpctl", "set-mute", str(node_id), "1" if muted else "0")

    def on_mic_changed(self, index):
        self.settings["mic"] = self.mic_combo.itemData(index)
        save_settings(self.settings)
        self.apply_saved_mic()
        self.refresh()

    def apply_saved_mic(self):
        """Points the mix at the saved microphone if it's plugged in.

        The choice is metadata, so PipeWire forgets it when it restarts; the
        app re-applies it on every refresh. A missing mic is left alone, so
        the config's mic keeps working until the saved one is plugged in.
        """
        saved = self.settings.get("mic")
        node_id = self.pw.node_id(MIC_IN)
        if not saved or node_id is None or self.pw.target_of(MIC_IN) == saved:
            return
        if self.pw.by_name(saved) is not None:
            set_target(node_id, saved)
            self.pw = PipeWire()

    def on_mode_changed(self):
        node_id = self.pw.node_id(SHARE_IN)
        if node_id is None:
            return
        if self.whole_system.isChecked():
            set_target(node_id, self.pw.default_sink)
        else:
            set_target(node_id, None)  # back to "Shared Audio" (config)
        self.refresh()

    def on_app_toggled(self, item):
        node_id = item.data(Qt.ItemDataRole.UserRole)
        shared = item.checkState() == Qt.CheckState.Checked
        set_target(node_id, SHARED_SINK if shared else None)

    def on_make_default(self):
        node_id = self.pw.node_id(VIRTUAL_MIC)
        if node_id is not None:
            run("wpctl", "set-default", str(node_id))
        self.refresh()

    # --- State

    def refresh(self):
        self.pw = PipeWire()
        if self.pw.by_name(VIRTUAL_MIC) is None:
            self.status.setText("⚠ Virtual microphone not found. Check that "
                                "~/.config/pipewire/pipewire.conf.d/60-mic-mixer.conf "
                                "exists and restart PipeWire.")
            return

        self.apply_saved_mic()
        current_mic = self.pw.target_of(MIC_IN)
        if not self.mic_combo.view().isVisible():
            self.mic_combo.blockSignals(True)
            self.mic_combo.clear()
            for node in self.pw.physical_mics():
                props = PipeWire.props(node)
                self.mic_combo.addItem(props.get("node.description", props["node.name"]), props["node.name"])
            index = self.mic_combo.findData(current_mic)
            if index < 0 and current_mic:
                self.mic_combo.addItem(f"{current_mic} (disconnected)", current_mic)
                index = self.mic_combo.count() - 1
            self.mic_combo.setCurrentIndex(index)
            self.mic_combo.blockSignals(False)

        whole = self.pw.target_of(SHARE_IN) != SHARED_SINK
        self.only_apps.blockSignals(True)
        self.whole_system.setChecked(whole)
        self.only_apps.setChecked(not whole)
        self.only_apps.blockSignals(False)
        self.apps.setEnabled(not whole)

        self.apps.blockSignals(True)
        self.apps.clear()
        for node in self.pw.app_streams():
            props = PipeWire.props(node)
            label = describe(props)
            if props.get("media.name") and props.get("media.name") != label:
                label += f" — {props['media.name']}"
            # Long tab titles: elide to the list width, full text on hover
            width = self.apps.viewport().width() - 40
            item = QListWidgetItem(self.apps.fontMetrics().elidedText(
                label, Qt.TextElideMode.ElideRight, width))
            item.setToolTip(label)
            item.setData(Qt.ItemDataRole.UserRole, node["id"])
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            shared = self.pw.targets.get(node["id"]) == SHARED_SINK
            item.setCheckState(Qt.CheckState.Checked if shared else Qt.CheckState.Unchecked)
            self.apps.addItem(item)
        if self.apps.count() == 0:
            item = QListWidgetItem("No apps are playing audio")
            item.setFlags(Qt.ItemFlag.NoItemFlags)
            self.apps.addItem(item)
        self.apps.blockSignals(False)

        for node_name, slider, mute in ((MIC_OUT, self.mic_slider, self.mic_mute),
                                        (SHARE_OUT, self.share_slider, self.share_mute)):
            node_id = self.pw.node_id(node_name)
            if node_id is None or slider.isSliderDown():
                continue
            volume, muted = get_volume(node_id)
            slider.blockSignals(True)
            slider.setValue(round(volume * 100))
            slider.blockSignals(False)
            slider.valueChanged.emit(slider.value())
            mute.setChecked(muted)

        is_default = self.pw.default_source == VIRTUAL_MIC
        self.default_button.setEnabled(not is_default)
        self.status.setText("✔ It's your default microphone." if is_default else "")


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("Mic Mixer")
    app.setDesktopFileName("mic-mixer")
    window = MicMixer()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
