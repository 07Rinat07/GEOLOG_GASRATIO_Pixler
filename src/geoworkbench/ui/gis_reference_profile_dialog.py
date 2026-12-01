"""Read-only value-model view of a calibrated exact-row MD profile."""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QObject, QPersistentModelIndex, QSize, Qt
from PySide6.QtWidgets import (
    QAbstractItemView, QDialog, QDialogButtonBox, QFrame, QHBoxLayout, QHeaderView, QLabel, QPushButton,
    QScrollArea, QSizePolicy, QSplitter, QTableView, QVBoxLayout, QWidget,
)

from geoworkbench.data.number_format import format_round_trip_number
from geoworkbench.services.gis_reference_calibration import CalibratedGisProfile, GisProfileRowStatus
from geoworkbench.services.gis_vsh_profile import GisVshProfile
from geoworkbench.services.localization import AppLanguage, Localizer
from geoworkbench.services.petrophysical_reference_models import PetrophysicalQuality
from geoworkbench.ui.gis_profile_qc import profile_qc_tooltip
from geoworkbench.ui.gis_reference_profile_track import GisReferenceProfileTrack
from geoworkbench.ui.window_geometry import fit_window_to_screen


MAX_PROFILE_PREVIEW_ROWS = 10_000


@dataclass(frozen=True, slots=True)
class GisProfileTabletRequest:
    """Explicit navigation intent, not permission to create a derived curve."""

    profile: CalibratedGisProfile | GisVshProfile
    row_index: int
    show_profile: bool = False


class _ProfileModel(QAbstractTableModel):
    """Python value rows, without native-owned per-cell item wrappers."""

    def __init__(self, profile: CalibratedGisProfile | GisVshProfile, localizer: Localizer, parent: QObject) -> None:
        super().__init__(parent)
        self.profile = profile
        self.localizer = localizer
        source = profile.calibration.source
        unit = (source.curve.unit if source.curve is not None else None) or source.required_unit
        self.headers = (
            localizer.text("petro_reference.profile_row"),
            localizer.text("petro_reference.profile_md"),
            localizer.text("petro_reference.profile_source", unit=unit),
            localizer.text("petro_reference.profile_estimate"),
            localizer.text("petro_reference.profile_qc"),
        )

    def rowCount(self, parent: QModelIndex | QPersistentModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self.profile.rows)

    def columnCount(self, parent: QModelIndex | QPersistentModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self.headers)

    def headerData(self, section: int, orientation: Qt.Orientation,
                   role: int = Qt.ItemDataRole.DisplayRole) -> object:
        if role == Qt.ItemDataRole.DisplayRole and orientation == Qt.Orientation.Horizontal:
            if 0 <= section < len(self.headers):
                return self.headers[section]
        return super().headerData(section, orientation, role)

    def data(self, index: QModelIndex | QPersistentModelIndex,
             role: int = Qt.ItemDataRole.DisplayRole) -> object:
        if (
            not index.isValid() or not 0 <= index.row() < len(self.profile.rows)
            or not 0 <= index.column() < len(self.headers)
        ):
            return None
        row = self.profile.rows[index.row()]
        if index.column() == 4 and role in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.ToolTipRole):
            if row.status is GisProfileRowStatus.ESTIMATED and row.estimate is not None:
                status = self.localizer.text("petro_reference." + row.estimate.quality.value)
            else:
                status = self.localizer.text("petro_reference.profile_" + row.status.value)
            return profile_qc_tooltip(status, row.issue) if role == Qt.ItemDataRole.ToolTipRole else status
        if role == Qt.ItemDataRole.ToolTipRole and index.column() == 3:
            return "—" if row.estimate is None else format_round_trip_number(row.estimate.value)
        if index.column() in (1, 2) and role in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.ToolTipRole):
            value = row.md_m if index.column() == 1 else row.source_value
            return "—" if value is None else format_round_trip_number(value)
        if role != Qt.ItemDataRole.DisplayRole:
            return None
        if index.column() == 0:
            return str(row.sample_index + 1)
        if index.column() == 3:
            return "—" if row.estimate is None else format(row.estimate.value, ".12g")
        return None

    def flags(self, index: QModelIndex | QPersistentModelIndex) -> Qt.ItemFlag:
        if not index.isValid():
            return Qt.ItemFlag.NoItemFlags
        return Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable


def _configure_profile_table(table: QTableView) -> None:
    table.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
    header = table.horizontalHeader()
    header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
    for column in (1, 2):
        table.resizeColumnToContents(column)
    header.setStretchLastSection(True)


def _profile_context_text(
    profile: CalibratedGisProfile | GisVshProfile, localizer: Localizer, *, method: str,
) -> str:
    calibration = profile.calibration
    parameters = dict(calibration.parameters)
    parameter_fields = (
        (("matrix", "matrix_density_g_cm3"), ("fluid", "fluid_density_g_cm3"))
        if calibration.source.method_id == "density-porosity-1"
        else (("clean", "clean_reference_api"), ("shale", "shale_reference_api"))
    )
    return "\n".join((
        localizer.text(
            "petro_reference.profile_context", method=method,
            curve=calibration.source.curve_key, calibration=calibration.calibration_id,
            top=format_round_trip_number(profile.md_bounds[0]),
            base=format_round_trip_number(profile.md_bounds[1]),
        ),
        localizer.text("petro_reference.tool_id") + ": " + calibration.tool_id,
        localizer.text("petro_reference.reviewer") + ": " + calibration.reviewer,
        *(
            localizer.text("petro_reference." + label) + ": "
            + format_round_trip_number(parameters[key])
            for label, key in parameter_fields
        ),
        localizer.text("petro_reference.evidence") + ": " + calibration.applicability_reference,
    ))


def _profile_context_scroll(parent: QWidget, text: str) -> QScrollArea:
    """Keep original profile provenance readable without displacing the table."""
    scroll = QScrollArea(parent)
    scroll.setObjectName("gis-profile-context-scroll")
    scroll.setFrameShape(QFrame.Shape.NoFrame)
    scroll.setWidgetResizable(True)
    scroll.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
    label = QLabel(text, scroll)
    label.setObjectName("gis-profile-context-text")
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(True)
    label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    scroll.setWidget(label)
    scroll.setMaximumHeight(label.fontMetrics().lineSpacing() * 4)
    return scroll


class GisReferenceProfileDialog(QDialog):
    def __init__(self, profile: CalibratedGisProfile, parent: QWidget | None = None,
                 *, language: AppLanguage = AppLanguage.RU,
                 allow_tablet_navigation: bool = False) -> None:
        super().__init__(parent)
        self.tablet_request: GisProfileTabletRequest | None = None
        self.profile = profile
        self.localizer = Localizer.create(language)
        self.setObjectName("gis-reference-profile-dialog")
        self.setWindowTitle(self.localizer.text("petro_reference.calculate_profile"))
        layout = QVBoxLayout(self)
        self.context_scroll = _profile_context_scroll(self, _profile_context_text(
            profile, self.localizer, method=profile.calibration.source.method_id,
        ))
        layout.addWidget(self.context_scroll)
        notice = QLabel(self.localizer.text("petro_reference.profile_notice"), self)
        notice.setWordWrap(True)
        layout.addWidget(notice)
        self.summary = QLabel(self.localizer.text(
            "petro_reference.profile_summary", total=profile.sample_count,
            estimated=profile.estimated_count, missing=profile.missing_count,
            invalid=profile.invalid_count,
            out_of_range=sum(
                row.estimate is not None and row.estimate.quality is not PetrophysicalQuality.VALID
                for row in profile.rows
            ),
        ), self)
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)
        self.table = QTableView(self)
        self.table.setObjectName("gis-reference-profile-table")
        self.model = _ProfileModel(profile, self.localizer, self.table)
        self.table.setModel(self.model)
        _configure_profile_table(self.table)
        splitter = QSplitter(Qt.Orientation.Horizontal, self)
        splitter.setChildrenCollapsible(False)
        self.track = GisReferenceProfileTrack(profile, self.localizer, splitter)
        splitter.addWidget(self.track)
        splitter.addWidget(self.table)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 2)
        splitter.setSizes([300, 620])
        self.table.selectionModel().currentRowChanged.connect(self._select_track_row)
        layout.addWidget(splitter)
        legend = QLabel(self.localizer.text("petro_reference.profile_track_legend"), self)
        legend.setWordWrap(True)
        layout.addWidget(legend)
        self.open_tablet = QPushButton(self.localizer.text("petro_reference.profile_open_tablet"), self)
        self.open_tablet.setObjectName("gis-profile-open-tablet")
        self.open_tablet.setEnabled(False)
        self.open_tablet.setVisible(allow_tablet_navigation)
        self.open_tablet.clicked.connect(self._request_tablet)
        layout.addWidget(self.open_tablet)
        self.show_in_tablet = QPushButton(self.localizer.text("petro_reference.profile_show_tablet"), self)
        self.show_in_tablet.setObjectName("gis-profile-show-tablet")
        self.show_in_tablet.setEnabled(False)
        self.show_in_tablet.setVisible(allow_tablet_navigation)
        self.show_in_tablet.clicked.connect(lambda _checked=False: self._request_tablet(show_profile=True))
        layout.addWidget(self.show_in_tablet)
        self._allow_tablet_navigation = allow_tablet_navigation
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, parent=self)
        buttons.button(QDialogButtonBox.StandardButton.Close).setText(self.localizer.text("common.close"))
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        fit_window_to_screen(self, preferred=QSize(1100, 680), minimum=QSize(520, 380))

    def _select_track_row(self, current: QModelIndex, _previous: QModelIndex) -> None:
        self.track.select_row(current.row() if current.isValid() else None)
        if hasattr(self, "show_in_tablet"):
            enabled = self._allow_tablet_navigation and self.track.selected_row is not None
            self.open_tablet.setEnabled(enabled)
            self.show_in_tablet.setEnabled(enabled)

    def _request_tablet(self, *, show_profile: bool = False) -> None:
        row = self.track.selected_row
        if not self._allow_tablet_navigation or row is None or not 0 <= row < len(self.profile.rows):
            return
        self.tablet_request = GisProfileTabletRequest(self.profile, row, show_profile)
        self.accept()



class GisVshProfileDialog(QDialog):
    """Separate reviewed Vsh table and optional explicit tablet handoff."""

    def __init__(self, profile: GisVshProfile, parent: QWidget | None = None,
                 *, language: AppLanguage = AppLanguage.RU,
                 allow_tablet_navigation: bool = False) -> None:
        super().__init__(parent)
        self.profile = profile
        self.tablet_request: GisProfileTabletRequest | None = None
        self._allow_tablet_navigation = allow_tablet_navigation
        localizer = Localizer.create(language)
        self.setObjectName("gis-vsh-profile-dialog")
        self.setWindowTitle(localizer.text("petro_reference.vsh_calculate"))
        layout = QVBoxLayout(self)
        # Keep the two independent evidence areas beside each other instead
        # of spending the compact window height on two stacked text blocks.
        provenance = QHBoxLayout()
        self.context_scroll = _profile_context_scroll(self, _profile_context_text(
            profile, localizer, method=profile.method_id,
        ))
        provenance.addWidget(self.context_scroll, 1)
        self.evidence_scroll = QScrollArea(self)
        self.evidence_scroll.setObjectName("gis-vsh-evidence-scroll")
        self.evidence_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.evidence_scroll.setWidgetResizable(True)
        self.evidence_scroll.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        evidence = QLabel(
            localizer.text("petro_reference.profile_track_legend") + "\n"
            + localizer.text("petro_reference.vsh_reviewer") + ": " + profile.reviewer
            + "\n" + localizer.text("petro_reference.vsh_evidence") + ": "
            + profile.applicability_reference, self.evidence_scroll,
        )
        evidence.setObjectName("gis-vsh-evidence-text")
        evidence.setTextFormat(Qt.TextFormat.PlainText)
        evidence.setWordWrap(True)
        evidence.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.evidence_scroll.setWidget(evidence)
        self.evidence_scroll.setMaximumHeight(evidence.fontMetrics().lineSpacing() * 6)
        provenance.addWidget(self.evidence_scroll, 1)
        layout.addLayout(provenance)
        notice = QLabel(localizer.text("petro_reference.vsh_notice"), self)
        notice.setWordWrap(True)
        layout.addWidget(notice)
        self.summary = QLabel(localizer.text(
            "petro_reference.profile_summary", total=len(profile.rows),
            estimated=sum(row.status is GisProfileRowStatus.ESTIMATED for row in profile.rows),
            missing=sum(row.status is GisProfileRowStatus.MISSING_SOURCE for row in profile.rows),
            invalid=sum(row.status is GisProfileRowStatus.INVALID_MEASUREMENT for row in profile.rows),
            out_of_range=sum(
                row.estimate is not None and row.estimate.quality is not PetrophysicalQuality.VALID
                for row in profile.rows
            ),
        ), self)
        self.summary.setObjectName("gis-vsh-profile-summary")
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)
        self.table = QTableView(self)
        self.table.setObjectName("gis-vsh-profile-table")
        self.model = _ProfileModel(profile, localizer, self.table)
        self.table.setModel(self.model)
        _configure_profile_table(self.table)
        splitter = QSplitter(Qt.Orientation.Horizontal, self)
        splitter.setChildrenCollapsible(False)
        self.track = GisReferenceProfileTrack(profile, localizer, splitter)
        splitter.addWidget(self.track)
        splitter.addWidget(self.table)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 2)
        splitter.setSizes([300, 620])
        self.table.selectionModel().currentRowChanged.connect(self._select_track_row)
        layout.addWidget(splitter, 1)
        self.show_in_tablet = QPushButton(localizer.text("petro_reference.profile_show_tablet"), self)
        self.show_in_tablet.setObjectName("gis-vsh-show-tablet")
        self.show_in_tablet.setEnabled(False)
        self.show_in_tablet.setVisible(allow_tablet_navigation)
        self.show_in_tablet.clicked.connect(self._request_tablet)
        layout.addWidget(self.show_in_tablet)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, parent=self)
        buttons.button(QDialogButtonBox.StandardButton.Close).setText(localizer.text("common.close"))
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        fit_window_to_screen(self, preferred=QSize(850, 620), minimum=QSize(420, 360))

    def _select_track_row(self, current: QModelIndex, _previous: QModelIndex) -> None:
        self.track.select_row(current.row() if current.isValid() else None)
        self.show_in_tablet.setEnabled(
            self._allow_tablet_navigation and self.track.selected_row is not None
        )

    def _request_tablet(self) -> None:
        row = self.track.selected_row
        if not self._allow_tablet_navigation or row is None or not 0 <= row < len(self.profile.rows):
            return
        self.tablet_request = GisProfileTabletRequest(self.profile, row, True)
        self.accept()

