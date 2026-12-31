from pathlib import Path

import numpy as np
import pytest
from openpyxl import load_workbook

from geoworkbench.domain.models import (
    CurveData,
    CurveMetadata,
    Dataset,
    DatasetSourceRevision,
    DatasetIndex,
    DatasetKind,
    DepthDomain,
    ExportProfile,
    IndexRole,
    IndexType,
    Project,
    Well,
)
from geoworkbench.data.lossless_las import parse_lossless_las
from geoworkbench.data.las_export_plan import LasExportVersion
from geoworkbench.data.las_import_report import LasImportReport, LasSourceSnapshot
from geoworkbench.project.dataset_export_controller import DatasetExportController
from geoworkbench.project.session import ProjectSession
from geoworkbench.services.depth_axis import DepthAxisReport, DepthDirection


def test_export_controller_uses_current_dataset(tmp_path, monkeypatch) -> None:
    dataset = Dataset(
        "dataset-1",
        "Dataset",
        DatasetKind.GTI,
        DepthDomain.MD,
        np.array([1.0]),
    )
    well = Well("well-1", "Well", datasets={dataset.dataset_id: dataset})
    session = ProjectSession(
        project=Project("project-1", "Project", wells={well.well_id: well}),
        current_well_id=well.well_id,
        current_dataset_id=dataset.dataset_id,
        source_documents={dataset.dataset_id: parse_lossless_las(b"~A\n1\n")},
    )
    captured: list[tuple[Dataset, Path, bool, object]] = []

    def fake_export(selected, target, *, overwrite=False, source_document=None, plan=None, finalize=None):
        assert plan is None
        assert finalize is None
        captured.append((selected, target, overwrite, source_document))
        return target

    monkeypatch.setattr(
        "geoworkbench.project.dataset_export_controller.export_las",
        fake_export,
    )
    target = tmp_path / "result.las"

    result = DatasetExportController(session).export_current_las(target, overwrite=True)

    assert result == target
    assert captured == [(dataset, target, True, session.source_documents[dataset.dataset_id])]


def test_export_controller_requires_current_dataset(tmp_path) -> None:
    with pytest.raises(RuntimeError, match="набор данных"):
        DatasetExportController(ProjectSession()).export_current_las(tmp_path / "result.las")


def test_export_controller_uses_initial_revision_after_daily_append(
    tmp_path, monkeypatch
) -> None:
    dataset = Dataset(
        "dataset-1",
        "Dataset",
        DatasetKind.GTI,
        DepthDomain.MD,
        np.array([1.0, 2.0]),
    )
    initial = parse_lossless_las(b"~V\nVERS. 2.0\n~A\n1\n")
    dataset.source_revisions.append(
        DatasetSourceRevision(
            source_revision_id="initial:dataset-1",
            artifact_id="initial-artifact",
            source_name="day-01.las",
            source_sha256=initial.sha256,
            size_bytes=initial.size_bytes,
            imported_at="2026-08-30T00:00:00Z",
            provider_kind="initial_import",
        )
    )
    well = Well("well-1", "Well", datasets={dataset.dataset_id: dataset})
    session = ProjectSession(
        project=Project("project-1", "Project", wells={well.well_id: well}),
        current_well_id=well.well_id,
        current_dataset_id=dataset.dataset_id,
        source_documents={"initial-artifact": initial},
    )
    captured: list[object] = []

    def fake_export(selected, target, *, overwrite=False, source_document=None, plan=None, finalize=None):
        assert finalize is None
        captured.append(source_document)
        return target

    monkeypatch.setattr(
        "geoworkbench.project.dataset_export_controller.export_las",
        fake_export,
    )

    DatasetExportController(session).export_current_las(tmp_path / "composite.las")

    assert captured == [initial]


def test_export_controller_exports_current_selection_to_csv_and_excel(tmp_path) -> None:
    dataset = Dataset(
        "dataset-1",
        "Dataset",
        DatasetKind.GTI,
        DepthDomain.MD,
        np.array([100.0, 101.0, 102.0]),
    )
    dataset.curves["rop"] = CurveData(
        CurveMetadata("rop", "ROP", "ROP", "m/h", None, dataset.dataset_id),
        np.array([10.0, 20.0, 30.0]),
    )
    well = Well("well-1", "Well", datasets={dataset.dataset_id: dataset})
    session = ProjectSession(
        project=Project("project-1", "Project", wells={well.well_id: well}),
        current_well_id=well.well_id,
        current_dataset_id=dataset.dataset_id,
    )
    controller = DatasetExportController(session)

    csv_target = controller.export_current_selection_text(
        tmp_path / "selection.csv", ["rop"], 101.0, 102.0
    )
    excel_target = controller.export_current_selection_excel(
        tmp_path / "selection.xlsx", ["rop"], 101.0, 102.0
    )

    assert csv_target.read_text(encoding="utf-8").splitlines() == [
        "DEPTH [m],ROP [m/h]",
        "101,20",
        "102,30",
    ]
    assert excel_target.read_bytes().startswith(b"PK")


def test_export_controller_saves_resolves_and_deletes_curve_profile() -> None:
    dataset = Dataset("dataset-1", "Dataset", DatasetKind.GTI, DepthDomain.MD, np.array([1.0]))
    dataset.curves["curve-c1"] = CurveData(
        CurveMetadata("curve-c1", "C1", "C1", "%", None, dataset.dataset_id),
        np.array([10.0]),
    )
    well = Well("well-1", "Well", datasets={dataset.dataset_id: dataset})
    session = ProjectSession(
        project=Project("project-1", "Project", wells={well.well_id: well}),
        current_well_id=well.well_id,
        current_dataset_id=dataset.dataset_id,
    )
    controller = DatasetExportController(session)

    profile = controller.save_selection_profile(" Gas ", ["curve-c1"])

    assert profile.name == "Gas"
    assert profile.curve_mnemonics == ("C1",)
    assert controller.resolve_profile_curve_ids(profile.profile_id) == ("curve-c1",)
    assert session.dirty is True
    controller.delete_selection_profile(profile.profile_id)
    assert session.project.export_profiles == {}


def test_export_controller_exports_current_dataset_to_json(tmp_path) -> None:
    dataset = Dataset("dataset-1", "Dataset", DatasetKind.GTI, DepthDomain.MD, np.array([1.0]))
    well = Well("well-1", "Well", datasets={dataset.dataset_id: dataset})
    session = ProjectSession(
        project=Project("project-1", "Project", wells={well.well_id: well}),
        current_well_id=well.well_id,
        current_dataset_id=dataset.dataset_id,
    )

    target = DatasetExportController(session).export_current_json(tmp_path / "dataset.json")

    assert '"dataset_id": "dataset-1"' in target.read_text(encoding="utf-8")


def test_export_profile_reports_missing_mnemonics() -> None:
    dataset = Dataset("dataset-1", "Dataset", DatasetKind.GTI, DepthDomain.MD, np.array([1.0]))
    well = Well("well-1", "Well", datasets={dataset.dataset_id: dataset})
    session = ProjectSession(
        project=Project("project-1", "Project", wells={well.well_id: well}),
        current_well_id=well.well_id,
        current_dataset_id=dataset.dataset_id,
    )
    session.project.export_profiles["gas"] = ExportProfile("gas", "Gas", ("C1",))

    with pytest.raises(ValueError, match="C1"):
        DatasetExportController(session).resolve_profile_curve_ids("gas")


def test_default_export_plan_uses_typed_header_null() -> None:
    dataset = Dataset(
        "dataset-1",
        "Dataset",
        DatasetKind.GTI,
        DepthDomain.MD,
        np.array([1.0]),
        headers={"NULL": "-999.25"},
    )
    well = Well("well-1", "Well", datasets={dataset.dataset_id: dataset})
    session = ProjectSession(
        project=Project("project-1", "Project", wells={well.well_id: well}),
        current_well_id=well.well_id,
        current_dataset_id=dataset.dataset_id,
    )

    plan = DatasetExportController(session).default_las_plan()

    assert plan.null_value == pytest.approx(-999.25)


def test_default_export_plan_preserves_source_version_wrap_and_null() -> None:
    dataset = Dataset("dataset-1", "Dataset", DatasetKind.GTI, DepthDomain.MD, np.array([1.0]))
    well = Well("well-1", "Well", datasets={dataset.dataset_id: dataset})
    report = LasImportReport(
        LasSourceSnapshot(
            Path("source.las"),
            1,
            "0" * 64,
            "utf-8",
            "lf",
            ("version", "well", "curve", "ascii"),
            "1.2",
            "YES",
            -999.25,
        ),
        DepthAxisReport(DepthDirection.UNKNOWN, 1.0, 1.0, None, True, 0, 0, 0),
        (),
    )
    session = ProjectSession(
        project=Project("project-1", "Project", wells={well.well_id: well}),
        current_well_id=well.well_id,
        current_dataset_id=dataset.dataset_id,
        import_reports={dataset.dataset_id: report},
    )

    plan = DatasetExportController(session).default_las_plan()

    assert plan.version is LasExportVersion.V1_2
    assert plan.wrap is True
    assert plan.null_value == pytest.approx(-999.25)


def test_default_export_plan_uses_declared_headers_without_source_report() -> None:
    dataset = Dataset(
        "dataset-1",
        "New LAS",
        DatasetKind.USER,
        DepthDomain.MD,
        np.array([0.0, 1.0]),
        headers={"NULL": "-999.0"},
        version_headers={"VERS": "1.2", "WRAP": "YES"},
    )
    well = Well("well-1", "Well", datasets={dataset.dataset_id: dataset})
    session = ProjectSession(
        project=Project("project-1", "Project", wells={well.well_id: well}),
        current_well_id=well.well_id,
        current_dataset_id=dataset.dataset_id,
    )

    plan = DatasetExportController(session).default_las_plan()

    assert plan.version is LasExportVersion.V1_2
    assert plan.wrap is True
    assert plan.null_value == pytest.approx(-999.0)


def test_export_controller_uses_one_resolved_report_for_csv_and_excel(tmp_path) -> None:
    from geoworkbench.services.report_definition import (
        ReportDefinition,
        ReportIntervalContext,
        ReportIntervalMode,
        ReportIntervalSelection,
        ReportProfile,
    )

    dataset = Dataset(
        "dataset-1",
        "Dataset",
        DatasetKind.GTI,
        DepthDomain.MD,
        np.array([100.0, 101.0, 102.0, 103.0]),
    )
    dataset.curves["rop"] = CurveData(
        CurveMetadata("rop", "ROP", "ROP", "m/h", None, dataset.dataset_id),
        np.array([10.0, 20.0, 30.0, 40.0]),
    )
    well = Well("well-1", "Well", datasets={dataset.dataset_id: dataset})
    session = ProjectSession(
        project=Project("project-1", "Project", wells={well.well_id: well}),
        current_well_id=well.well_id,
        current_dataset_id=dataset.dataset_id,
    )
    controller = DatasetExportController(session)
    definition = ReportDefinition(
        "selection:dataset-1",
        "Selection",
        ReportProfile.COMBINED,
        dataset.dataset_id,
        dataset.active_index_id or "",
        ReportIntervalSelection(ReportIntervalMode.SELECTION),
        curve_ids=("rop",),
    )

    resolved = controller.resolve_report(
        definition,
        context=ReportIntervalContext(selection_range=(101.0, 102.0)),
        require_curves=True,
    )
    csv_target = controller.export_resolved_report_text(
        tmp_path / "report.csv", resolved
    )
    xlsx_target = controller.export_resolved_report_excel(
        tmp_path / "report.xlsx", resolved
    )

    assert resolved.interval.bounds == (101.0, 102.0)
    assert csv_target.read_text(encoding="utf-8").splitlines() == [
        "DEPTH [m],ROP [m/h]",
        "101,20",
        "102,30",
    ]
    assert xlsx_target.read_bytes().startswith(b"PK")


def test_resolved_report_exports_active_numeric_time_interval(tmp_path) -> None:
    from geoworkbench.services.report_definition import (
        ReportDefinition,
        ReportIntervalContext,
        ReportIntervalMode,
        ReportIntervalSelection,
        ReportProfile,
    )

    dataset = Dataset(
        "dataset-time",
        "GS2 multipart",
        DatasetKind.GTI,
        DepthDomain.MD,
        np.array([100.0, 101.0, 102.0, 103.0]),
    )
    time_index = DatasetIndex(
        "time",
        "TIME",
        IndexType.RELATIVE_TIME,
        IndexRole.TIME,
        "s",
        np.array([0.0, 1.0, 2.0, 3.0]),
    )
    dataset.add_index(time_index, make_active=True)
    dataset.curves["tg"] = CurveData(
        CurveMetadata("tg", "TG", "TG", "%", "Total gas", dataset.dataset_id),
        np.array([10.0, 20.0, 30.0, 40.0]),
    )
    well = Well("well-time", "Well", datasets={dataset.dataset_id: dataset})
    session = ProjectSession(
        project=Project("project-time", "Project", wells={well.well_id: well}),
        current_well_id=well.well_id,
        current_dataset_id=dataset.dataset_id,
    )
    controller = DatasetExportController(session)
    definition = ReportDefinition(
        "selection:dataset-time",
        "Time selection",
        ReportProfile.GAS,
        dataset.dataset_id,
        time_index.index_id,
        ReportIntervalSelection(ReportIntervalMode.SELECTION),
        language="en",
        curve_ids=("tg",),
    )
    resolved = controller.resolve_report(
        definition,
        context=ReportIntervalContext(selection_range=(1.0, 2.0)),
        require_curves=True,
    )

    csv_target = controller.export_resolved_report_text(
        tmp_path / "time.csv", resolved
    )
    xlsx_target = controller.export_resolved_report_excel(
        tmp_path / "time.xlsx", resolved, language="en"
    )

    assert csv_target.read_text(encoding="utf-8").splitlines() == [
        "TIME [s],TG [%]",
        "1,20",
        "2,30",
    ]
    workbook = load_workbook(xlsx_target, data_only=True)
    data_rows = list(workbook["Data"].values)
    metadata = dict(workbook["Metadata"].values)
    assert data_rows[1:] == [(1.0, 20.0), (2.0, 30.0)]
    assert metadata["Interval start"] == 1.0
    assert metadata["Interval end"] == 2.0


def test_export_controller_uses_one_resolved_report_for_docx_and_html(tmp_path) -> None:
    from geoworkbench.services.report_definition import (
        ReportDefinition,
        ReportIntervalContext,
        ReportIntervalMode,
        ReportIntervalSelection,
        ReportProfile,
    )

    dataset = Dataset(
        "dataset-1",
        "Dataset",
        DatasetKind.GTI,
        DepthDomain.MD,
        np.array([100.0, 101.0, 102.0]),
    )
    dataset.curves["rop"] = CurveData(
        CurveMetadata("rop", "ROP", "ROP", "m/h", "ROP", dataset.dataset_id),
        np.array([0.0, np.nan, 30.0]),
    )
    well = Well("well-1", "Well", datasets={dataset.dataset_id: dataset})
    session = ProjectSession(
        project=Project("project-1", "Project", wells={well.well_id: well}),
        current_well_id=well.well_id,
        current_dataset_id=dataset.dataset_id,
    )
    controller = DatasetExportController(session)
    definition = ReportDefinition(
        "selection:dataset-1",
        "Selection",
        ReportProfile.COMBINED,
        dataset.dataset_id,
        dataset.active_index_id or "",
        ReportIntervalSelection(ReportIntervalMode.SELECTION),
        language="en",
        curve_ids=("rop",),
        channel_mnemonics=("ROP", "H2S"),
    )
    resolved = controller.resolve_report(
        definition,
        context=ReportIntervalContext(selection_range=(100.0, 101.0)),
        require_curves=True,
    )

    docx_target = controller.export_resolved_report_docx(
        tmp_path / "report.docx", resolved, language="en"
    )
    html_target = controller.export_resolved_report_html(
        tmp_path / "report.html", resolved, language="en"
    )

    assert docx_target.read_bytes().startswith(b"PK")
    html = html_target.read_text(encoding="utf-8")
    assert 'data-state="zero">0</td>' in html
    assert 'data-state="missing">—</td>' in html
    assert 'data-state="unavailable">#N/A</td>' in html
