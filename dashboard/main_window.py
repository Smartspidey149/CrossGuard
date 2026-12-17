from __future__ import annotations

import csv
import json
import logging
import os
from pathlib import Path

import cv2
from PySide6 import QtCore, QtGui, QtWidgets

from config import AppSettings, OUTPUT_DIR, RiskSettings, load_settings, save_settings
from core.detector import RoadUserDetector
from core.video_source import display_video_source, parse_video_source
from dashboard.live_monitor import AnalysisWorker
from dashboard.styles import APP_STYLE
from hardware.arduino_controller import ArduinoController, available_serial_ports
from reporting.report_exporter import export_events


RISK_COLORS = {
    "SAFE": "#49c17c",
    "CAUTION": "#efbe42",
    "DANGER": "#eb5660",
}


class CameraScanner(QtCore.QThread):
    cameras_found = QtCore.Signal(list)

    def run(self) -> None:
        self.cameras_found.emit(RoadUserDetector.camera_indices())


class MainWindow(QtWidgets.QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("CrossGuard — Road Safety Intelligence")
        self.resize(1500, 940)
        self.setMinimumSize(1120, 740)
        self.setStyleSheet(APP_STYLE)
        self.worker: AnalysisWorker | None = None
        self.arduino = ArduinoController()
        self.arduino.start()
        self._risk_state = "SAFE"
        self._event_rows: list[dict[str, str]] = []
        self._camera_scanner: CameraScanner | None = None
        self._latest_session: dict[str, object] | None = None
        self._build_ui()
        self._load_history()
        self._refresh_ports()
        self._poll_timer = QtCore.QTimer(self)
        self._poll_timer.timeout.connect(self._refresh_video)
        self._poll_timer.start(40)
        self.arduino.status_changed.connect(self._on_arduino_status)
        self.arduino.acknowledgement.connect(self._on_arduino_ack)
        self.arduino.error_occurred.connect(self._show_error)
        self.arduino.connect_port(None)

    def _build_ui(self) -> None:
        root = QtWidgets.QWidget()
        layout = QtWidgets.QHBoxLayout(root)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.setCentralWidget(root)

        sidebar = QtWidgets.QFrame()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(220)
        side_layout = QtWidgets.QVBoxLayout(sidebar)
        side_layout.setContentsMargins(15, 22, 14, 18)
        logo = QtWidgets.QLabel("CROSSGUARD")
        logo.setObjectName("Logo")
        side_layout.addWidget(logo)
        subtitle = QtWidgets.QLabel("ROAD SAFETY INTELLIGENCE")
        subtitle.setObjectName("Muted")
        subtitle.setStyleSheet("font-size: 8pt; letter-spacing: 1px;")
        side_layout.addWidget(subtitle)
        side_layout.addSpacing(28)

        self.stack = QtWidgets.QStackedWidget()
        self.monitor_page = self._build_monitor_page()
        self.history_page = self._build_history_page()
        self.reports_page = self._build_reports_page()
        self.hardware_page = self._build_hardware_page()
        self.settings_page = self._build_settings_page()
        for page in (
            self.monitor_page,
            self.history_page,
            self.reports_page,
            self.hardware_page,
            self.settings_page,
        ):
            self.stack.addWidget(page)

        nav_items = (
            ("Dashboard", 0),
            ("Live Monitoring", 0),
            ("Video Analysis", 0),
            ("Event History", 1),
            ("Reports", 2),
            ("Hardware", 3),
            ("Settings", 4),
        )
        self.nav_buttons = []
        for label, page_index in nav_items:
            button = QtWidgets.QPushButton(label)
            button.setObjectName("Nav")
            button.setProperty("active", label == "Dashboard")
            button.clicked.connect(
                lambda *_, idx=page_index, text=label: self._navigate(idx, text)
            )
            side_layout.addWidget(button)
            self.nav_buttons.append((button, label))
        side_layout.addStretch(1)
        version = QtWidgets.QLabel("EXPERIMENTAL PROTOTYPE\nLOCAL PROCESSING")
        version.setObjectName("Muted")
        version.setStyleSheet("font-size: 8pt;")
        side_layout.addWidget(version)
        layout.addWidget(sidebar)

        right = QtWidgets.QWidget()
        right_layout = QtWidgets.QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(0)
        topbar = QtWidgets.QFrame()
        topbar.setObjectName("Topbar")
        top_layout = QtWidgets.QHBoxLayout(topbar)
        top_layout.setContentsMargins(24, 12, 24, 12)
        self.page_title = QtWidgets.QLabel("Dashboard")
        self.page_title.setObjectName("PageTitle")
        top_layout.addWidget(self.page_title)
        top_layout.addStretch(1)
        self.system_status = QtWidgets.QLabel("●  SYSTEM READY")
        self.system_status.setStyleSheet(f"color: {RISK_COLORS['SAFE']}; font-weight: 600;")
        top_layout.addWidget(self.system_status)
        self.clock_label = QtWidgets.QLabel()
        self.clock_label.setObjectName("Muted")
        top_layout.addSpacing(18)
        top_layout.addWidget(self.clock_label)
        self._clock_timer = QtCore.QTimer(self)
        self._clock_timer.timeout.connect(
            lambda: self.clock_label.setText(QtCore.QDateTime.currentDateTime().toString("ddd, dd MMM yyyy  HH:mm:ss"))
        )
        self._clock_timer.start(1000)
        self._clock_timer.timeout.emit()
        right_layout.addWidget(topbar)
        right_layout.addWidget(self.stack, 1)
        layout.addWidget(right, 1)

        self.setStatusBar(QtWidgets.QStatusBar())
        self.statusBar().showMessage("Local inference · Experimental risk estimates")

    def _build_monitor_page(self) -> QtWidgets.QWidget:
        page = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(page)
        layout.setContentsMargins(22, 18, 22, 18)
        layout.setSpacing(14)

        controls = QtWidgets.QFrame()
        controls.setObjectName("Card")
        control_layout = QtWidgets.QHBoxLayout(controls)
        control_layout.setContentsMargins(12, 9, 12, 9)
        self.source_combo = QtWidgets.QComboBox()
        self.source_combo.setEditable(True)
        self.source_combo.setMinimumWidth(280)
        self.source_combo.addItems(["Camera 0", "Camera 1", "Camera 2", "Camera 3"])
        self.source_combo.setCurrentText("Camera 0")
        control_layout.addWidget(QtWidgets.QLabel("SOURCE"))
        control_layout.addWidget(self.source_combo, 1)
        browse = QtWidgets.QPushButton("Browse video")
        browse.clicked.connect(self._browse_video)
        control_layout.addWidget(browse)
        self.scan_button = QtWidgets.QPushButton("Detect cameras")
        self.scan_button.clicked.connect(self._scan_cameras)
        control_layout.addWidget(self.scan_button)
        self.start_button = QtWidgets.QPushButton("Start analysis")
        self.start_button.setObjectName("Primary")
        self.start_button.clicked.connect(self._start_analysis)
        control_layout.addWidget(self.start_button)
        self.stop_button = QtWidgets.QPushButton("Stop")
        self.stop_button.setObjectName("Danger")
        self.stop_button.setEnabled(False)
        self.stop_button.clicked.connect(self._stop_analysis)
        control_layout.addWidget(self.stop_button)
        self.record_button = QtWidgets.QPushButton("●  Save annotated video")
        self.record_button.setCheckable(True)
        self.record_button.clicked.connect(self._toggle_recording)
        control_layout.addWidget(self.record_button)
        layout.addWidget(controls)

        body = QtWidgets.QHBoxLayout()
        body.setSpacing(14)
        video_card = QtWidgets.QFrame()
        video_card.setObjectName("Card")
        video_layout = QtWidgets.QVBoxLayout(video_card)
        video_heading = QtWidgets.QHBoxLayout()
        video_heading.addWidget(QtWidgets.QLabel("LIVE VIDEO FEED"))
        video_heading.addStretch(1)
        self.video_status = QtWidgets.QLabel("IDLE")
        self.video_status.setObjectName("Muted")
        video_heading.addWidget(self.video_status)
        video_layout.addLayout(video_heading)
        self.video_view = QtWidgets.QLabel("Select a video or camera source to begin")
        self.video_view.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        self.video_view.setMinimumSize(520, 360)
        self.video_view.setStyleSheet(
            "background: #090c10; border: 1px solid #252d37; border-radius: 8px; color: #788491;"
        )
        video_layout.addWidget(self.video_view, 1)
        self.video_footer = QtWidgets.QLabel("Video frames are processed locally on this computer.")
        self.video_footer.setObjectName("Muted")
        video_layout.addWidget(self.video_footer)
        body.addWidget(video_card, 3)

        metrics = QtWidgets.QWidget()
        metrics_layout = QtWidgets.QVBoxLayout(metrics)
        metrics_layout.setContentsMargins(0, 0, 0, 0)
        metrics_layout.setSpacing(12)
        risk_card = self._card()
        risk_layout = QtWidgets.QVBoxLayout(risk_card)
        risk_layout.addWidget(self._muted_label("CURRENT RISK"))
        self.risk_label = QtWidgets.QLabel("SAFE")
        self.risk_label.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        self.risk_label.setMinimumHeight(78)
        self.risk_label.setStyleSheet(
            f"color: {RISK_COLORS['SAFE']}; font-size: 27pt; font-weight: 700;"
            "background: #13251e; border-radius: 10px;"
        )
        risk_layout.addWidget(self.risk_label)
        self.interaction_label = QtWidgets.QLabel("No active interactions")
        self.interaction_label.setObjectName("Muted")
        self.interaction_label.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        risk_layout.addWidget(self.interaction_label)
        metrics_layout.addWidget(risk_card)

        count_card = self._card()
        counts = QtWidgets.QGridLayout(count_card)
        counts.addWidget(self._muted_label("TRACKED ROAD USERS"), 0, 0, 1, 2)
        self.pedestrian_value = self._metric_value("0")
        self.motorcycle_value = self._metric_value("0")
        self.vehicle_value = self._metric_value("0")
        self.fps_value = self._metric_value("0.0")
        for row, label, value in (
            (1, "Pedestrians", self.pedestrian_value),
            (2, "Motorcycles", self.motorcycle_value),
            (3, "Other vehicles", self.vehicle_value),
            (4, "Processing FPS", self.fps_value),
        ):
            counts.addWidget(QtWidgets.QLabel(label), row, 0)
            counts.addWidget(value, row, 1, alignment=QtCore.Qt.AlignmentFlag.AlignRight)
        metrics_layout.addWidget(count_card)

        track_card = self._card()
        track_layout = QtWidgets.QVBoxLayout(track_card)
        track_layout.addWidget(self._muted_label("ACTIVE TRACK IDS"))
        self.track_ids_value = QtWidgets.QLabel("—")
        self.track_ids_value.setWordWrap(True)
        track_layout.addWidget(self.track_ids_value)
        self.arduino_summary = QtWidgets.QLabel("Arduino · Checking ports")
        self.arduino_summary.setObjectName("Muted")
        track_layout.addWidget(self.arduino_summary)
        metrics_layout.addWidget(track_card)
        metrics_layout.addStretch(1)
        body.addWidget(metrics, 1)
        layout.addLayout(body, 3)

        event_card = self._card()
        event_layout = QtWidgets.QVBoxLayout(event_card)
        header = QtWidgets.QHBoxLayout()
        header.addWidget(QtWidgets.QLabel("RECENT RISK EVENTS"))
        header.addStretch(1)
        history_button = QtWidgets.QPushButton("View history")
        history_button.clicked.connect(lambda: self._navigate(1, "Event History"))
        header.addWidget(history_button)
        event_layout.addLayout(header)
        self.recent_table = self._create_event_table()
        self.recent_table.setMaximumHeight(180)
        event_layout.addWidget(self.recent_table)
        layout.addWidget(event_card, 2)
        return page

    def _build_history_page(self) -> QtWidgets.QWidget:
        page = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(page)
        layout.setContentsMargins(24, 22, 24, 22)
        heading = QtWidgets.QLabel("Recorded risk events")
        heading.setObjectName("PageTitle")
        layout.addWidget(heading)
        self.history_table = self._create_event_table()
        layout.addWidget(self.history_table, 1)
        buttons = QtWidgets.QHBoxLayout()
        buttons.addStretch(1)
        export = QtWidgets.QPushButton("Export all events to CSV")
        export.setObjectName("Primary")
        export.clicked.connect(self._export_events)
        buttons.addWidget(export)
        layout.addLayout(buttons)
        return page

    def _build_reports_page(self) -> QtWidgets.QWidget:
        page = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(page)
        layout.setContentsMargins(24, 22, 24, 22)
        heading = QtWidgets.QLabel("Reports & session data")
        heading.setObjectName("PageTitle")
        layout.addWidget(heading)
        card = self._card()
        card_layout = QtWidgets.QVBoxLayout(card)
        card_layout.addWidget(QtWidgets.QLabel("LOCAL OUTPUTS"))
        self.output_path_label = QtWidgets.QLabel(str(OUTPUT_DIR))
        self.output_path_label.setWordWrap(True)
        self.output_path_label.setObjectName("Muted")
        card_layout.addWidget(self.output_path_label)
        card_layout.addWidget(
            QtWidgets.QLabel(
                "Each analysis session stores tracking.csv, events.csv, a session summary "
                "and any annotated recordings in separate folders."
            )
        )
        buttons = QtWidgets.QHBoxLayout()
        export = QtWidgets.QPushButton("Export all events")
        export.clicked.connect(self._export_events)
        open_folder = QtWidgets.QPushButton("Open outputs folder")
        open_folder.clicked.connect(self._open_outputs)
        buttons.addWidget(export)
        buttons.addWidget(open_folder)
        buttons.addStretch(1)
        card_layout.addLayout(buttons)
        layout.addWidget(card)
        layout.addStretch(1)
        return page

    def _build_hardware_page(self) -> QtWidgets.QWidget:
        page = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(page)
        layout.setContentsMargins(24, 22, 24, 22)
        heading = QtWidgets.QLabel("Arduino warning system")
        heading.setObjectName("PageTitle")
        layout.addWidget(heading)
        card = self._card()
        card_layout = QtWidgets.QVBoxLayout(card)
        card_layout.addWidget(QtWidgets.QLabel("SERIAL CONNECTION · 9600 BAUD"))
        port_row = QtWidgets.QHBoxLayout()
        self.port_combo = QtWidgets.QComboBox()
        self.port_combo.setMinimumWidth(260)
        port_row.addWidget(self.port_combo, 1)
        refresh = QtWidgets.QPushButton("Refresh ports")
        refresh.clicked.connect(self._refresh_ports)
        port_row.addWidget(refresh)
        self.connect_arduino_button = QtWidgets.QPushButton("Connect")
        self.connect_arduino_button.setObjectName("Primary")
        self.connect_arduino_button.clicked.connect(self._connect_arduino)
        port_row.addWidget(self.connect_arduino_button)
        disconnect = QtWidgets.QPushButton("Disconnect")
        disconnect.clicked.connect(self.arduino.disconnect_port)
        port_row.addWidget(disconnect)
        card_layout.addLayout(port_row)
        self.hardware_status = QtWidgets.QLabel("Disconnected")
        self.hardware_status.setObjectName("Muted")
        card_layout.addWidget(self.hardware_status)
        card_layout.addWidget(
            QtWidgets.QLabel("D8 red · D9 yellow · D10 green · D11 buzzer")
        )
        test = QtWidgets.QPushButton("Run hardware test: SAFE → CAUTION → DANGER → SAFE")
        test.clicked.connect(self.arduino.test_hardware)
        card_layout.addWidget(test)
        layout.addWidget(card)
        layout.addStretch(1)
        return page

    def _build_settings_page(self) -> QtWidgets.QWidget:
        page = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(page)
        layout.setContentsMargins(24, 22, 24, 22)
        heading = QtWidgets.QLabel("Analysis settings")
        heading.setObjectName("PageTitle")
        layout.addWidget(heading)
        card = self._card()
        form = QtWidgets.QFormLayout(card)
        form.setContentsMargins(20, 20, 20, 20)
        self.confidence_spin = QtWidgets.QDoubleSpinBox()
        self.confidence_spin.setRange(0.05, 0.95)
        self.confidence_spin.setSingleStep(0.05)
        self.confidence_spin.setValue(0.25)
        self.image_size_spin = QtWidgets.QSpinBox()
        self.image_size_spin.setRange(160, 1280)
        self.image_size_spin.setSingleStep(32)
        self.image_size_spin.setValue(512)
        self.caution_ratio_spin = QtWidgets.QDoubleSpinBox()
        self.caution_ratio_spin.setRange(0.01, 0.5)
        self.caution_ratio_spin.setSingleStep(0.005)
        self.caution_ratio_spin.setDecimals(3)
        self.caution_ratio_spin.setValue(0.075)
        self.danger_ratio_spin = QtWidgets.QDoubleSpinBox()
        self.danger_ratio_spin.setRange(0.005, 0.5)
        self.danger_ratio_spin.setSingleStep(0.005)
        self.danger_ratio_spin.setDecimals(3)
        self.danger_ratio_spin.setValue(0.035)
        self.conflict_zone_edit = QtWidgets.QLineEdit()
        self.conflict_zone_edit.setPlaceholderText("[[0.4,0.4],[0.6,0.4],[0.6,0.8],[0.4,0.8]]")
        form.addRow("YOLO confidence threshold", self.confidence_spin)
        form.addRow("Inference image size (pixels)", self.image_size_spin)
        form.addRow("CAUTION predicted separation (frame diagonal ratio)", self.caution_ratio_spin)
        form.addRow("DANGER predicted separation (frame diagonal ratio)", self.danger_ratio_spin)
        form.addRow("Optional conflict zone polygon (normalized x/y)", self.conflict_zone_edit)
        note = QtWidgets.QLabel(
            "Risk thresholds operate on pixel-space motion and are experimental. "
            "They are not physical distance or collision-probability thresholds."
        )
        note.setWordWrap(True)
        note.setObjectName("Muted")
        form.addRow(note)
        save = QtWidgets.QPushButton("Save settings")
        save.setObjectName("Primary")
        save.clicked.connect(self._save_settings)
        form.addRow(save)
        layout.addWidget(card)
        layout.addStretch(1)
        self._load_settings_into_form()
        return page

    @staticmethod
    def _card() -> QtWidgets.QFrame:
        card = QtWidgets.QFrame()
        card.setObjectName("Card")
        return card

    @staticmethod
    def _muted_label(text: str) -> QtWidgets.QLabel:
        label = QtWidgets.QLabel(text)
        label.setObjectName("Muted")
        return label

    @staticmethod
    def _metric_value(text: str) -> QtWidgets.QLabel:
        label = QtWidgets.QLabel(text)
        label.setStyleSheet("font-size: 15pt; font-weight: 650; color: #f3f5f7;")
        return label

    @staticmethod
    def _create_event_table() -> QtWidgets.QTableWidget:
        table = QtWidgets.QTableWidget(0, 5)
        table.setHorizontalHeaderLabels(["Time", "State", "Object IDs", "Objects", "Description"])
        table.horizontalHeader().setSectionResizeMode(0, QtWidgets.QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(1, QtWidgets.QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(2, QtWidgets.QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(3, QtWidgets.QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(4, QtWidgets.QHeaderView.ResizeMode.Stretch)
        table.verticalHeader().setVisible(False)
        table.setAlternatingRowColors(True)
        table.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        return table

    def _navigate(self, index: int, title: str) -> None:
        self.stack.setCurrentIndex(index)
        self.page_title.setText(title)
        for button, label in self.nav_buttons:
            button.setProperty("active", label == title)
            button.style().unpolish(button)
            button.style().polish(button)

    def _browse_video(self) -> None:
        path, _ = QtWidgets.QFileDialog.getOpenFileName(
            self,
            "Select a video file",
            str(Path.home()),
            "Video files (*.mp4 *.avi *.mov *.mkv *.m4v *.wmv *.webm *.mpeg *.mpg)",
        )
        if path:
            self.source_combo.setEditText(path)

    def _scan_cameras(self) -> None:
        self.scan_button.setEnabled(False)
        self.video_status.setText("Scanning camera indexes…")
        self._camera_scanner = CameraScanner(self)
        self._camera_scanner.cameras_found.connect(self._on_cameras_found)
        self._camera_scanner.finished.connect(lambda: self.scan_button.setEnabled(True))
        self._camera_scanner.start()

    def _on_cameras_found(self, indexes: list[int]) -> None:
        for index in indexes:
            label = f"Camera {index}"
            if self.source_combo.findText(label) < 0:
                self.source_combo.addItem(label)
        self.video_status.setText(
            f"Found {len(indexes)} camera(s)" if indexes else "No camera indexes detected"
        )
        if indexes and self.source_combo.currentText().startswith("Camera"):
            self.source_combo.setCurrentText(f"Camera {indexes[0]}")

    def _start_analysis(self) -> None:
        if self.worker is not None and self.worker.isRunning():
            return
        try:
            source = parse_video_source(self.source_combo.currentText())
            source_label = display_video_source(source)
            settings = load_settings()
        except (ValueError, OSError) as exc:
            self._show_error(str(exc))
            return
        self.worker = AnalysisWorker(source, source_label, settings)
        self.worker.status_changed.connect(self._on_video_status)
        self.worker.event_created.connect(self._on_event)
        self.worker.error_occurred.connect(self._show_error)
        self.worker.session_finished.connect(self._on_session_finished)
        self.worker.finished.connect(self._on_analysis_finished)
        self.worker.start()
        self.worker.set_recording(self.record_button.isChecked())
        self.start_button.setEnabled(False)
        self.stop_button.setEnabled(True)
        self.video_footer.setText(f"Session: {self.worker.session_id}")

    def _stop_analysis(self) -> None:
        if self.worker is not None and self.worker.isRunning():
            self.worker.request_stop()
            self.video_status.setText("Stopping after current frame…")
            self.stop_button.setEnabled(False)

    def _toggle_recording(self, enabled: bool) -> None:
        self.record_button.setText(
            "■  Recording enabled" if enabled else "●  Save annotated video"
        )
        if self.worker is not None and self.worker.isRunning():
            self.worker.set_recording(enabled)

    def _refresh_video(self) -> None:
        if self.worker is None or not self.worker.isRunning():
            return
        frame, metrics = self.worker.snapshot()
        if frame is None:
            return
        height, width = frame.shape[:2]
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        image = QtGui.QImage(
            rgb.data, width, height, rgb.strides[0], QtGui.QImage.Format.Format_RGB888
        ).copy()
        pixmap = QtGui.QPixmap.fromImage(image).scaled(
            self.video_view.size(),
            QtCore.Qt.AspectRatioMode.KeepAspectRatio,
            QtCore.Qt.TransformationMode.SmoothTransformation,
        )
        self.video_view.setPixmap(pixmap)
        self._update_metrics(metrics)

    def _update_metrics(self, metrics: dict[str, object]) -> None:
        risk = str(metrics.get("risk", "SAFE"))
        if risk != self._risk_state:
            self._risk_state = risk
            self.arduino.set_risk_state(risk)
        color = RISK_COLORS.get(risk, RISK_COLORS["SAFE"])
        self.risk_label.setText(risk)
        self.risk_label.setStyleSheet(
            f"color: {color}; font-size: 27pt; font-weight: 700;"
            f"background: {color}22; border-radius: 10px;"
        )
        interactions = int(metrics.get("active_interactions", 0))
        self.interaction_label.setText(
            f"{interactions} active interaction(s)" if interactions else "No active interactions"
        )
        self.pedestrian_value.setText(str(metrics.get("pedestrians", 0)))
        self.motorcycle_value.setText(str(metrics.get("motorcycles", 0)))
        self.vehicle_value.setText(str(metrics.get("vehicles", 0)))
        self.fps_value.setText(f"{float(metrics.get('fps', 0.0)):.1f}")
        ids = metrics.get("track_ids", [])
        self.track_ids_value.setText(", ".join(f"#{track_id}" for track_id in ids) if ids else "—")
        self.video_status.setText(str(metrics.get("status", "Connected")).upper())
        self.system_status.setText(f"●  {str(metrics.get('status', 'ANALYSING')).upper()}")

    def _on_video_status(self, status: str) -> None:
        self.video_status.setText(status.upper())
        self.system_status.setText(f"●  {status.upper()}")

    def _on_event(self, event) -> None:
        row = {
            "timestamp": event.timestamp,
            "risk_level": event.risk_level,
            "track_ids": "|".join(str(value) for value in event.track_ids),
            "object_classes": "|".join(event.object_classes),
            "description": event.description,
        }
        self._event_rows.append(row)
        self._insert_event_row(self.recent_table, row, newest_first=True)
        self._insert_event_row(self.history_table, row, newest_first=True)

    @staticmethod
    def _insert_event_row(table: QtWidgets.QTableWidget, row: dict[str, str], newest_first: bool) -> None:
        index = 0 if newest_first else table.rowCount()
        table.insertRow(index)
        values = (
            row.get("timestamp", ""),
            row.get("risk_level", ""),
            row.get("track_ids", ""),
            row.get("object_classes", ""),
            row.get("description", ""),
        )
        for column, value in enumerate(values):
            item = QtWidgets.QTableWidgetItem(value)
            if column == 1:
                item.setForeground(QtGui.QColor(RISK_COLORS.get(value, "#aab4bf")))
            table.setItem(index, column, item)
        while table.rowCount() > 200:
            table.removeRow(table.rowCount() - 1)

    def _on_session_finished(self, summary: dict[str, object]) -> None:
        self._latest_session = summary
        self.video_footer.setText(
            f"Session finished · {summary['frames_processed']} frames · "
            f"Report: {summary['events_csv']}"
        )
        self._load_history()

    def _on_analysis_finished(self) -> None:
        self.start_button.setEnabled(True)
        self.stop_button.setEnabled(False)
        self.video_status.setText("IDLE")
        self.system_status.setText("●  SYSTEM READY")
        self.system_status.setStyleSheet(f"color: {RISK_COLORS['SAFE']}; font-weight: 600;")
        if self._risk_state != "SAFE":
            self._risk_state = "SAFE"
            self.arduino.set_risk_state("SAFE")
        self.risk_label.setText("SAFE")
        self.risk_label.setStyleSheet(
            f"color: {RISK_COLORS['SAFE']}; font-size: 27pt; font-weight: 700;"
            "background: #13251e; border-radius: 10px;"
        )
        self.interaction_label.setText("No active interactions")
        self.record_button.setChecked(False)
        self._toggle_recording(False)

    def _load_history(self) -> None:
        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        events_root = OUTPUT_DIR / "events"
        events_root.mkdir(parents=True, exist_ok=True)
        rows: list[dict[str, str]] = []
        for path in sorted(events_root.glob("*/events.csv")):
            try:
                with path.open("r", newline="", encoding="utf-8-sig") as file:
                    rows.extend(csv.DictReader(file))
            except OSError as exc:
                logging.warning("Could not read event history %s: %s", path, exc)
        rows.sort(key=lambda row: row.get("timestamp", ""), reverse=True)
        self._event_rows = rows[:200]
        self.history_table.setRowCount(0)
        self.recent_table.setRowCount(0)
        for row in self._event_rows:
            self._insert_event_row(self.history_table, row, newest_first=False)
        for row in self._event_rows[:8]:
            self._insert_event_row(self.recent_table, row, newest_first=False)

    def _export_events(self) -> None:
        suggested = str(OUTPUT_DIR / "reports" / "crossguard_events.csv")
        destination, _ = QtWidgets.QFileDialog.getSaveFileName(
            self, "Export event history", suggested, "CSV files (*.csv)"
        )
        if not destination:
            return
        try:
            count = export_events(OUTPUT_DIR / "events", Path(destination))
        except (OSError, ValueError) as exc:
            self._show_error(str(exc))
            return
        self.statusBar().showMessage(f"Exported {count} event record(s) to {destination}", 6000)

    def _open_outputs(self) -> None:
        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        try:
            os.startfile(str(OUTPUT_DIR))
        except OSError as exc:
            self._show_error(f"Could not open outputs folder: {exc}")

    def _refresh_ports(self) -> None:
        selected = self.port_combo.currentData() if hasattr(self, "port_combo") else None
        if not hasattr(self, "port_combo"):
            return
        self.port_combo.clear()
        self.port_combo.addItem("Automatic detection", None)
        for device, description in available_serial_ports():
            self.port_combo.addItem(f"{device} — {description}", device)
        index = self.port_combo.findData(selected)
        if index >= 0:
            self.port_combo.setCurrentIndex(index)

    def _connect_arduino(self) -> None:
        self.arduino.connect_port(self.port_combo.currentData())

    def _on_arduino_status(self, status: str, port: str) -> None:
        self.hardware_status.setText(f"{status}" + (f" · {port}" if port else ""))
        self.arduino_summary.setText(
            "Arduino · " + (f"{status} ({port})" if port else status)
        )
        self.connect_arduino_button.setEnabled(status != "Connected")

    def _on_arduino_ack(self, message: str) -> None:
        self.statusBar().showMessage(f"Arduino: {message}", 2500)

    def _load_settings_into_form(self) -> None:
        try:
            settings = load_settings()
        except ValueError as exc:
            self._show_error(str(exc))
            return
        self.confidence_spin.setValue(settings.confidence)
        self.image_size_spin.setValue(settings.image_size)
        self.caution_ratio_spin.setValue(settings.risk.caution_cpa_ratio)
        self.danger_ratio_spin.setValue(settings.risk.danger_cpa_ratio)
        self.conflict_zone_edit.setText(
            json.dumps(settings.risk.conflict_zone) if settings.risk.conflict_zone else ""
        )

    def _save_settings(self) -> None:
        if self.danger_ratio_spin.value() > self.caution_ratio_spin.value():
            self._show_error("DANGER separation ratio cannot exceed CAUTION ratio.")
            return
        try:
            zone_text = self.conflict_zone_edit.text().strip()
            zone_values = json.loads(zone_text) if zone_text else []
            if not isinstance(zone_values, list) or any(
                not isinstance(point, list) or len(point) != 2
                for point in zone_values
            ):
                raise ValueError(
                    "Conflict zone must be a JSON list of normalized [x, y] points."
                )
            settings = AppSettings(
                confidence=self.confidence_spin.value(),
                image_size=self.image_size_spin.value(),
                risk=RiskSettings(
                    caution_cpa_ratio=self.caution_ratio_spin.value(),
                    danger_cpa_ratio=self.danger_ratio_spin.value(),
                    conflict_zone=tuple(
                        (float(point[0]), float(point[1])) for point in zone_values
                    ),
                ),
            )
            save_settings(settings)
        except (OSError, ValueError) as exc:
            self._show_error(str(exc))
            return
        self.statusBar().showMessage("Settings saved; they apply to the next analysis session.", 5000)

    def _show_error(self, message: str) -> None:
        logging.error("%s", message)
        self.statusBar().showMessage(message, 10000)
        self.system_status.setText("●  ATTENTION")
        self.system_status.setStyleSheet("color: #efbe42; font-weight: 600;")

    def closeEvent(self, event: QtGui.QCloseEvent) -> None:
        if self.worker is not None and self.worker.isRunning():
            self.worker.request_stop()
            if not self.worker.wait(5000):
                self.statusBar().showMessage("Waiting for the current video frame to finish…")
                event.ignore()
                self.worker.finished.connect(self.close)
                return
        self.arduino.requestInterruption()
        self.arduino.wait(1500)
        super().closeEvent(event)
