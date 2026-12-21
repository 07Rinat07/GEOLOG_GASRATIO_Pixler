from dataclasses import replace
import fitz
import numpy as np
import pytest
from unittest.mock import MagicMock
from PySide6.QtCore import QMarginsF, QRectF, QSizeF, Qt
from PySide6.QtGui import QColor, QImage, QPageLayout, QPageSize, QPainter, QPdfWriter, QPen

from geoworkbench.domain.models import (
    CurveData,
    CurveMetadata,
    Dataset,
    DatasetKind,
    DepthDomain,
    CuttingsComponent,
    CuttingsSample,
    MasterlogColumnTemplate,
    MasterlogCurveStyle,
    MasterlogHeaderElement,
    MasterlogTemplate,
    LithologyInterval,
    ProjectLithotype,
    StratigraphyInterval,
)
from geoworkbench.project.session import ProjectSession
from geoworkbench.printing import masterlog_renderer
from geoworkbench.printing.image_assets import create_svg_asset
from geoworkbench.printing.masterlog_renderer import (
    MasterlogRenderError,
    curve_x_range,
    curve_display_range,
    export_masterlog_pdf,
    masterlog_depth_range,
    masterlog_lithology_legend_entries,
    masterlog_column_groups,
    masterlog_page_ranges,
    masterlog_size_mm,
    paint_masterlog,
    render_masterlog_to_printer,
    _aligned_depth_grid_values,
    _build_masterlog_render_context,
    _header_text,
    _page_orientation,
    _paint_annotations,
    _paint_column_grid,
    _paint_curve_column,
    _paint_depth_axis,
    _paint_sample_interpretations,
    _parameter_symbol_x,
    _rich_text_alignment,
    _rich_text_to_plain,
    visible_lithology_intervals,
    masterlog_curve_bindings,
    masterlog_curve_style,
)
from geoworkbench.printing.masterlog_output import MasterlogOutputSettings
from geoworkbench.printing.report_visual_system import REPORT_BRAND_WORDMARK, modern_oilfield_report_profile
from geoworkbench.printing.masterlog_presets import BUILTIN_MASTERLOG_FORM_PRESETS
from geoworkbench.services.localization import AppLanguage


def make_template() -> MasterlogTemplate:
    return MasterlogTemplate(
        "standard",
        "Standard",
        page_format="roll",
        header_height_mm=40.0,
        header_elements=[
            MasterlogHeaderElement(
                "title", "field", 5.0, 5.0, 80.0, 10.0, {"field": "project.name"}
            ),
            MasterlogHeaderElement("line", "line", 5.0, 20.0, 100.0, 0.5, {"color": "#000000"}),
        ],
        columns=[
            MasterlogColumnTemplate("depth", "Depth", "depth", 25.0),
            MasterlogColumnTemplate("gas", "Gas", "curves", 45.0, ["TG", "C1"], show_legend=True),
        ],
        properties={"body_height_mm": 300.0},
    )



def test_masterlog_neutral_chrome_uses_shared_report_profile(qapp, monkeypatch) -> None:
    base = modern_oilfield_report_profile()
    visual = replace(
        base,
        palette=replace(
            base.palette,
            page="#FAFBFC",
            text="#102030",
            border="#405060",
            border_strong="#203040",
            table_alt="#E1E2E3",
            accent_soft="#D1D2D3",
            critical="#A01020",
        ),
    )
    monkeypatch.setattr(
        masterlog_renderer,
        "modern_oilfield_report_profile",
        lambda: visual,
    )

    image = QImage(320, 320, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.white)
    painter = QPainter(image)
    pen_colors: list[str] = []
    fill_colors: list[str] = []

    class CapturePainter:
        def __getattr__(self, name):
            return getattr(painter, name)

        def setPen(self, pen):
            resolved = pen if isinstance(pen, QPen) else QPen(pen)
            pen_colors.append(resolved.color().name())
            painter.setPen(pen)

        def fillRect(self, *args):
            fill = args[-1]
            if isinstance(fill, QColor):
                fill_colors.append(fill.name())
            painter.fillRect(*args)

    capture = CapturePainter()
    try:
        empty_template = MasterlogTemplate(
            "chrome",
            "Chrome",
            page_format="roll",
            header_height_mm=5.0,
            columns=[],
            properties={"body_height_mm": 25.0},
        )
        paint_masterlog(
            capture,
            QRectF(0.0, 0.0, 250.0, 300.0),
            empty_template,
            ProjectSession(),
        )

        grid = MasterlogColumnTemplate(
            "grid",
            "Grid",
            "depth",
            30.0,
            grid_x=True,
            grid_y=True,
            grid_major_divisions=2,
            grid_minor_divisions=2,
            grid_alpha=1.0,
        )
        _paint_column_grid(capture, QRectF(0.0, 0.0, 100.0, 100.0), grid, (0.0, 10.0))
        masterlog_renderer._paint_image_placeholder(
            capture,
            QRectF(5.0, 5.0, 60.0, 30.0),
            {},
            AppLanguage.EN,
        )
        masterlog_renderer._paint_column_heading(
            capture,
            QRectF(5.0, 40.0, 80.0, 20.0),
            MasterlogColumnTemplate("title", "Depth", "depth", 30.0),
            None,
            {},
        )
        masterlog_renderer._paint_lithotype_swatch(
            capture,
            QRectF(5.0, 65.0, 40.0, 20.0),
            {"lithotype_id": "missing"},
            AppLanguage.EN,
            {},
        )
        explicit_color = "#112233"
        masterlog_renderer._paint_header_element(
            capture,
            MasterlogHeaderElement(
                "explicit",
                "text",
                5.0,
                90.0,
                60.0,
                15.0,
                {"text": "Explicit", "color": explicit_color},
            ),
            ProjectSession(),
            empty_template,
            None,
            AppLanguage.EN,
            {},
        )
    finally:
        painter.end()

    assert visual.palette.page.casefold() in fill_colors
    assert visual.palette.accent_soft.casefold() in fill_colors
    for value in (
        visual.palette.text,
        visual.palette.border,
        visual.palette.border_strong,
        visual.palette.critical,
    ):
        assert value.casefold() in pen_colors
    assert explicit_color.casefold() in pen_colors


def test_masterlog_size_uses_mm_template_geometry() -> None:
    size = masterlog_size_mm(make_template())

    assert size.width() == 70.0
    assert size.height() == 340.0


def test_factory_header_text_uses_requested_language_with_safe_fallback() -> None:
    element = MasterlogHeaderElement(
        "localized-title",
        "text",
        0.0,
        0.0,
        50.0,
        5.0,
        {
            "text": "РУССКИЙ",
            "text_ru": "РУССКИЙ",
            "text_kk": "ҚАЗАҚША",
            "text_en": "ENGLISH",
        },
    )
    template = make_template()
    session = ProjectSession()

    assert _header_text(element, session, template, AppLanguage.RU) == "РУССКИЙ"
    assert _header_text(element, session, template, AppLanguage.KK) == "ҚАЗАҚША"
    assert _header_text(element, session, template, AppLanguage.EN) == "ENGLISH"


def test_print_interpretation_converts_saved_rich_rock_description_to_text() -> None:
    assert (
        _rich_text_to_plain("<p><b>Песчаник</b>, мелкозернистый.<br/>Кварцевый.</p>")
        == "Песчаник, мелкозернистый.\nКварцевый."
    )


def test_print_interpretation_preserves_alignment_and_clips_long_text(qapp) -> None:
    session = make_session_with_curves()
    assert session.current_well is not None
    session.current_well.cuttings.append(
        CuttingsSample(
            "long-description",
            100.0,
            120.0,
            description=(
                '<p style="text-align:right">'
                + "Очень длинное геологическое описание " * 80
                + "</p>"
            ),
            description_word_wrap=False,
        )
    )
    image = QImage(120, 200, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(0xFFFFFFFF)
    painter = QPainter(image)

    _paint_sample_interpretations(
        painter,
        QRectF(0.0, 0.0, 120.0, 200.0),
        session,
        (100.0, 200.0),
    )
    painter.end()

    assert (
        _rich_text_alignment('<p style="text-align:right">Описание</p>')
        == Qt.AlignmentFlag.AlignRight
    )
    assert all(
        image.pixelColor(x, y).name() == "#ffffff"
        for y in range(50, image.height())
        for x in range(image.width())
    )


def test_masterlog_pdf_export_is_independent_and_atomic(qapp, tmp_path) -> None:
    target = tmp_path / "masterlog.pdf"

    result = export_masterlog_pdf(make_template(), ProjectSession(), target)

    assert result == target
    assert target.read_bytes().startswith(b"%PDF")
    assert target.stat().st_size > 500
    with fitz.open(target) as document:
        text = "\n".join(page.get_text() for page in document)
    assert REPORT_BRAND_WORDMARK in text


def make_session_with_curves() -> ProjectSession:
    dataset = Dataset(
        "dataset-1",
        "Well log",
        DatasetKind.GTI,
        DepthDomain.MD,
        np.array([100.0, 125.0, 150.0, 175.0, 200.0]),
    )
    dataset.upsert_curve("TG", np.array([1.0, 10.0, 100.0, np.nan, 1000.0]))
    dataset.upsert_curve("C1", np.array([2.0, 4.0, 8.0, 16.0, 32.0]))
    session = ProjectSession()
    session.add_dataset(dataset, "Well")
    return session



def test_paginated_masterlog_reuses_one_render_context(monkeypatch) -> None:
    session = make_session_with_curves()
    template = make_template()
    template.page_format = "A4"
    seen_contexts: list[object] = []
    context_builds = 0
    original_builder = masterlog_renderer._build_masterlog_render_context

    def counted_builder(*args, **kwargs):
        nonlocal context_builds
        context_builds += 1
        return original_builder(*args, **kwargs)

    def capture_page(*_args, **kwargs) -> None:
        seen_contexts.append(kwargs["_render_context"])

    class FakePageLayout:
        @staticmethod
        def fullRect(_unit):
            return QRectF(0.0, 0.0, 297.0, 210.0)

    class FakeDevice:
        def __init__(self) -> None:
            self.new_page_calls = 0

        @staticmethod
        def width() -> int:
            return 1200

        @staticmethod
        def height() -> int:
            return 850

        @staticmethod
        def pageLayout() -> FakePageLayout:
            return FakePageLayout()

        def newPage(self) -> bool:
            self.new_page_calls += 1
            return True

    monkeypatch.setattr(
        masterlog_renderer,
        "_build_masterlog_render_context",
        counted_builder,
    )
    monkeypatch.setattr(masterlog_renderer, "paint_masterlog", capture_page)
    monkeypatch.setattr(
        masterlog_renderer,
        "masterlog_page_ranges",
        lambda *_args, **_kwargs: ((100.0, 150.0), (150.0, 200.0)),
    )
    monkeypatch.setattr(
        masterlog_renderer,
        "masterlog_column_groups",
        lambda value, _width: (tuple(value.columns),),
    )

    device = FakeDevice()
    masterlog_renderer.paint_masterlog_pages(
        object(),  # painter is intentionally unused by the patched page renderer
        device,
        template,
        session,
    )

    assert context_builds == 1
    assert len(seen_contexts) == 2
    assert seen_contexts[0] is seen_contexts[1]
    assert device.new_page_calls == 1


def test_paginated_masterlog_uses_physical_printer_paint_rect(monkeypatch) -> None:
    session = make_session_with_curves()
    template = make_template()
    template.page_format = "A4"
    targets: list[QRectF] = []
    canvas_sizes: list[QSizeF] = []
    pagination_sizes: list[QSizeF] = []

    class FakePageLayout:
        @staticmethod
        def fullRect(_unit):
            return QRectF(0.0, 0.0, 210.0, 297.0)

        @staticmethod
        def paintRectPixels(_resolution):
            return QRectF(23.0, 31.0, 1800.0, 2500.0)

    class FakeDevice:
        @staticmethod
        def width() -> int:
            return 2480

        @staticmethod
        def height() -> int:
            return 3508

        @staticmethod
        def resolution() -> int:
            return 300

        @staticmethod
        def pageLayout() -> FakePageLayout:
            return FakePageLayout()

        @staticmethod
        def newPage() -> bool:
            return True

    def capture_page(_painter, target, *_args, **kwargs) -> None:
        targets.append(target)
        canvas_sizes.append(kwargs["canvas_size_mm"])

    def capture_ranges(*_args, **kwargs):
        pagination_sizes.append(kwargs["page_size_mm"])
        return ((100.0, 150.0),)

    monkeypatch.setattr(masterlog_renderer, "paint_masterlog", capture_page)
    monkeypatch.setattr(masterlog_renderer, "masterlog_page_ranges", capture_ranges)
    monkeypatch.setattr(
        masterlog_renderer,
        "masterlog_column_groups",
        lambda value, _width: (tuple(value.columns),),
    )

    masterlog_renderer.paint_masterlog_pages(
        object(),
        FakeDevice(),
        template,
        session,
    )

    assert len(targets) == 1
    assert targets[0].x() == 23.0
    assert targets[0].y() == 31.0
    assert targets[0].width() == 1800.0
    assert targets[0].height() == 2500.0
    expected_width_mm = 1800.0 * 25.4 / 300.0
    expected_height_mm = 2500.0 * 25.4 / 300.0
    assert len(canvas_sizes) == 1
    assert canvas_sizes[0].width() == pytest.approx(expected_width_mm)
    assert canvas_sizes[0].height() == pytest.approx(expected_height_mm)
    assert len(pagination_sizes) == 1
    assert pagination_sizes[0].width() == pytest.approx(expected_width_mm)
    assert pagination_sizes[0].height() == pytest.approx(expected_height_mm)
    assert targets[0].width() / canvas_sizes[0].width() == pytest.approx(300.0 / 25.4)
    assert targets[0].height() / canvas_sizes[0].height() == pytest.approx(300.0 / 25.4)


def test_masterlog_render_context_indexes_visible_geology_once() -> None:
    session = make_session_with_curves()
    assert session.current_well is not None
    session.current_well.cuttings.extend(
        [
            CuttingsSample("above", 100.0, 110.0),
            CuttingsSample("page", 145.0, 155.0, calcite_percent=25.0),
            CuttingsSample("below", 190.0, 200.0),
        ]
    )
    session.current_well.lithology.extend(
        [
            LithologyInterval("l1", 100.0, 120.0, "sand"),
            LithologyInterval("l2", 145.0, 155.0, "sand"),
        ]
    )
    session.current_well.stratigraphy.extend(
        [
            StratigraphyInterval("s1", 90.0, 130.0, "K"),
            StratigraphyInterval("s2", 145.0, 180.0, "Pg"),
        ]
    )

    context = _build_masterlog_render_context(make_template(), session)

    assert [item.sample_id for item in context.cuttings_index.overlapping(140.0, 160.0)] == [
        "page"
    ]
    assert [item.interval_id for item in context.lithology_index.overlapping(140.0, 160.0)] == [
        "l2"
    ]
    assert [
        item.interval_id for item in context.stratigraphy_index.overlapping(140.0, 160.0)
    ] == ["s2"]
    assert context.has_sample_calcimetry is True


def test_fixed_a4_columns_are_centered_in_same_box_as_paired_header(monkeypatch) -> None:
    session = make_session_with_curves()
    template = MasterlogTemplate(
        "a4-centered",
        "A4 centered",
        page_format="A4",
        header_height_mm=34.0,
        columns=[MasterlogColumnTemplate("body", "Body", "depth", 200.0)],
        properties={"orientation": "portrait"},
    )
    painter = MagicMock()
    monkeypatch.setattr(masterlog_renderer, "_masterlog_column_heading_height", lambda _t: 10.0)
    monkeypatch.setattr(masterlog_renderer, "_paint_column_heading", lambda *args, **kwargs: None)

    masterlog_renderer._paint_columns(
        painter,
        template,
        QSizeF(210.0, 297.0),
        session,
        None,
        template.columns,
        AppLanguage.RU,
        _build_masterlog_render_context(template, session),
    )

    rect = painter.drawRect.call_args_list[0].args[0]
    assert rect.left() == pytest.approx(5.0)
    assert rect.width() == pytest.approx(200.0)
    assert rect.right() == pytest.approx(205.0)


def test_masterlog_depth_scale_controls_roll_height() -> None:
    session = make_session_with_curves()
    template = make_template()
    template.depth_scale = 500

    assert masterlog_depth_range(session) == (100.0, 200.0)
    assert masterlog_size_mm(template, session).height() == 252.0


def test_masterlog_roll_size_uses_actual_vertical_column_heading_height() -> None:
    session = make_session_with_curves()
    template = make_template()
    template.depth_scale = 500
    template.columns[0].properties["title_orientation"] = "vertical_bottom_to_top"

    assert masterlog_size_mm(template, session).height() == 264.0


def test_masterlog_ratio_curve_uses_continuous_polyline() -> None:
    session = make_session_with_curves()
    dataset = session.current_dataset
    assert dataset is not None
    dataset.upsert_curve(
        "PIXLER_C1_C2",
        np.asarray([2.0, 2.5, 3.0, 3.5, 4.0], dtype=np.float64),
    )
    column = MasterlogColumnTemplate(
        "ratios",
        "Gas ratios",
        "curves",
        45.0,
        ["PIXLER_C1_C2"],
    )
    painter = MagicMock()

    _paint_curve_column(
        painter,
        QRectF(0.0, 0.0, 100.0, 200.0),
        column,
        dataset,
        (100.0, 200.0),
        {},
    )

    painter.drawPath.assert_called_once()
    painter.drawEllipse.assert_not_called()


def test_masterlog_dense_ratio_uses_one_bounded_polyline_path() -> None:
    depth = np.linspace(100.0, 200.0, 5_001)
    dataset = Dataset(
        "dense-masterlog-ratio",
        "Dense masterlog ratio",
        DatasetKind.GTI,
        DepthDomain.MD,
        depth,
    )
    dataset.upsert_curve("C1_C2", 2.0 + np.sin(depth * 0.4))
    column = MasterlogColumnTemplate(
        "ratios",
        "Gas ratios",
        "curves",
        45.0,
        ["C1_C2"],
    )
    painter = MagicMock()
    rect = QRectF(0.0, 0.0, 45.0, 200.0)

    _paint_curve_column(
        painter,
        rect,
        column,
        dataset,
        (100.0, 200.0),
        {},
    )

    painter.drawPath.assert_called_once()
    painter.drawEllipse.assert_not_called()


def test_masterlog_ordinary_gas_curves_keep_polylines() -> None:
    session = make_session_with_curves()
    dataset = session.current_dataset
    assert dataset is not None
    column = make_template().columns[1]
    painter = MagicMock()

    _paint_curve_column(
        painter,
        QRectF(0.0, 0.0, 100.0, 200.0),
        column,
        dataset,
        (100.0, 200.0),
        {},
    )

    painter.drawPath.assert_called()
    painter.drawEllipse.assert_not_called()


def test_masterlog_curve_range_supports_auto_linear_and_logarithmic() -> None:
    dataset = make_session_with_curves().current_dataset
    assert dataset is not None
    column = make_template().columns[1]

    assert curve_x_range(column, dataset) == (1.0, 1000.0)


def test_masterlog_curve_range_uses_saved_vendor_curve_mapping() -> None:
    session = make_session_with_curves()
    dataset = session.current_dataset
    assert dataset is not None
    vendor = dataset.upsert_curve("VENDOR_TOTAL", np.array([20.0, 40.0, 60.0, 80.0, 100.0]))
    template = MasterlogTemplate(
        "mapped",
        "Mapped",
        columns=[MasterlogColumnTemplate("gas", "Gas", "curves", 40.0, ["CUSTOM_TG"])],
        properties={
            "dataset_curve_bindings": {dataset.dataset_id: {"CUSTOM_TG": vendor.metadata.curve_id}}
        },
    )
    bindings = masterlog_curve_bindings(template, dataset)

    assert curve_x_range(template.columns[0], dataset, bindings) == (20.0, 100.0)


def test_masterlog_curve_uses_individual_style_and_range() -> None:
    dataset = make_session_with_curves().current_dataset
    assert dataset is not None
    column = MasterlogColumnTemplate(
        "gas",
        "Gas",
        "curves",
        50.0,
        ["TG", "C1"],
        x_min=0.0,
        x_max=1000.0,
        curve_styles={"C1": MasterlogCurveStyle("#00aa00", 3.0, "dot", 1.0, 40.0)},
    )

    style = masterlog_curve_style(column, "C1", 1)

    assert style.color == "#00aa00"
    assert style.width == 3.0
    assert style.line_style == "dot"
    assert curve_display_range(column, dataset, "C1") == (1.0, 40.0)
    assert curve_display_range(column, dataset, "TG") == (0.0, 1000.0)


def test_masterlog_column_grid_draws_configured_major_and_minor_lines(qapp) -> None:
    image = QImage(100, 100, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill("white")
    column = MasterlogColumnTemplate(
        "gas",
        "Gas",
        "curves",
        40.0,
        grid_x=True,
        grid_y=True,
        grid_major_divisions=2,
        grid_minor_divisions=2,
        grid_alpha=1.0,
    )
    painter = QPainter(image)

    _paint_column_grid(
        painter,
        QRectF(10.0, 10.0, 80.0, 80.0),
        column,
        (50.0, 100.0),
    )
    painter.end()

    assert image.pixelColor(50, 25).name() != "#ffffff"
    assert image.pixelColor(25, 50).name() != "#ffffff"


def test_masterlog_depth_grid_uses_round_five_metre_major_values() -> None:
    values = _aligned_depth_grid_values((47.0, 97.0), 1)

    assert values == tuple((float(depth), True) for depth in range(50, 100, 5))


def test_masterlog_depth_grid_adds_minor_subdivisions_between_major_values() -> None:
    values = _aligned_depth_grid_values((47.0, 57.0), 5)

    assert (50.0, True) in values
    assert (51.0, False) in values
    assert (55.0, True) in values
    assert (56.0, False) in values


def test_masterlog_depth_grid_keeps_five_metre_major_step_for_page_orientations() -> None:
    portrait = _aligned_depth_grid_values((100.0, 222.5), 1)
    landscape = _aligned_depth_grid_values((100.0, 179.0), 1)

    assert [value for value, major in portrait if major][:4] == [100.0, 105.0, 110.0, 115.0]
    assert [value for value, major in landscape if major][:4] == [
        100.0,
        105.0,
        110.0,
        115.0,
    ]


def test_masterlog_depth_minor_grid_does_not_follow_x_subdivision_setting() -> None:
    def horizontal_positions(minor_divisions: int) -> tuple[float, ...]:
        painter = MagicMock()
        column = MasterlogColumnTemplate(
            "depth-grid",
            "Depth grid",
            "curves",
            40.0,
            grid_x=False,
            grid_y=True,
            grid_minor_divisions=minor_divisions,
            grid_alpha=1.0,
        )
        _paint_column_grid(
            painter,
            QRectF(10.0, 10.0, 80.0, 80.0),
            column,
            (50.0, 100.0),
        )
        return tuple(round(call.args[0].y1(), 6) for call in painter.drawLine.call_args_list)

    assert horizontal_positions(2) == horizontal_positions(10)


def test_masterlog_column_grid_respects_print_visibility(qapp) -> None:
    image = QImage(100, 100, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill("white")
    column = MasterlogColumnTemplate(
        "gas",
        "Gas",
        "curves",
        40.0,
        grid_x=True,
        grid_y=True,
        grid_alpha=1.0,
        grid_print=False,
    )
    painter = QPainter(image)

    _paint_column_grid(
        painter,
        QRectF(10.0, 10.0, 80.0, 80.0),
        column,
        (47.0, 97.0),
    )
    painter.end()

    assert image.pixelColor(50, 50).name() == "#ffffff"


@pytest.mark.parametrize(
    ("grid_y", "grid_print"),
    [(False, True), (True, False)],
)
def test_masterlog_depth_labels_do_not_bypass_horizontal_grid_visibility(
    qapp,
    grid_y: bool,
    grid_print: bool,
) -> None:
    painter = MagicMock()
    column = MasterlogColumnTemplate(
        "depth",
        "Depth",
        "depth",
        20.0,
        grid_y=grid_y,
        grid_print=grid_print,
    )

    _paint_column_grid(painter, QRectF(0.0, 0.0, 20.0, 100.0), column, (50.0, 100.0))
    _paint_depth_axis(painter, QRectF(0.0, 0.0, 20.0, 100.0), (50.0, 100.0))

    painter.drawLine.assert_not_called()
    assert painter.drawText.call_count == 11


def test_parameter_symbol_x_follows_linear_and_log_column_scale() -> None:
    dataset = make_session_with_curves().current_dataset
    assert dataset is not None
    column = make_template().columns[1]
    rect = QRectF(0.0, 0.0, 100.0, 200.0)

    linear = _parameter_symbol_x(rect, column, dataset, "TG", 150.0)
    column.x_scale = "logarithmic"
    logarithmic = _parameter_symbol_x(rect, column, dataset, "TG", 150.0)

    assert linear == pytest.approx(9.91, abs=0.1)
    assert logarithmic == pytest.approx(66.67, abs=0.1)
    assert _parameter_symbol_x(rect, column, dataset, "ROP", 150.0) is None
    column.x_scale = "logarithmic"
    assert curve_x_range(column, dataset) == (1.0, 1000.0)


def test_masterlog_pdf_renders_active_dataset_curves(qapp, tmp_path) -> None:
    target = tmp_path / "curves.pdf"

    export_masterlog_pdf(make_template(), make_session_with_curves(), target)

    assert target.read_bytes().startswith(b"%PDF")
    assert target.stat().st_size > 1000


def test_masterlog_renders_lithology_and_description_columns(qapp) -> None:
    session = make_session_with_curves()
    assert session.current_well is not None
    session.project.lithotypes["sand"] = ProjectLithotype(
        "sand", "SS", "Песчаник", "Sandstone", "sedimentary", "#facc15", "solid"
    )
    session.current_well.lithology = [
        LithologyInterval("layer", 110.0, 160.0, "sand", "Песчаник мелкозернистый")
    ]
    template = MasterlogTemplate(
        "geology",
        "Geology",
        depth_scale=500,
        header_height_mm=40.0,
        columns=[
            MasterlogColumnTemplate("lith", "Lithology", "lithology", 30.0),
            MasterlogColumnTemplate("description", "Description", "text", 50.0),
        ],
    )
    image = QImage(800, 2520, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(0xFFFFFFFF)
    painter = QPainter(image)
    paint_masterlog(painter, QRectF(0.0, 0.0, 800.0, 2520.0), template, session)
    painter.end()

    color = image.pixelColor(100, 1000)
    assert color.red() > 200 and color.green() > 150 and color.blue() < 80
    assert visible_lithology_intervals(session.current_well.lithology, (100.0, 150.0)) == (
        session.current_well.lithology[0],
    )


def test_masterlog_lithology_legend_uses_system_catalog_and_selected_interval() -> None:
    session = make_session_with_curves()
    assert session.current_well is not None
    session.current_well.lithology = [
        LithologyInterval("sandstone", 110.0, 120.0, "sandstone"),
        LithologyInterval("outside", 170.0, 180.0, "limestone"),
    ]
    session.current_well.cuttings = [
        CuttingsSample(
            "sample",
            125.0,
            135.0,
            [CuttingsComponent("clay", 100.0)],
        )
    ]

    entries = masterlog_lithology_legend_entries(session, (100.0, 150.0), AppLanguage.EN, "used")

    assert [entry.lithotype_id for entry in entries] == ["sandstone", "clay"]
    assert [entry.name for entry in entries] == ["Sandstone", "Clay"]
    assert entries[0].color != "#b0b0b0"
    assert entries[0].pattern_key != "solid"


def test_masterlog_renders_dynamic_lithology_legend(qapp) -> None:
    session = make_session_with_curves()
    template = make_template()
    template.header_elements.append(
        MasterlogHeaderElement(
            "legend",
            "lithology_legend",
            1.0,
            22.0,
            68.0,
            16.0,
            {"scope": "all", "columns": 4, "show_code": True},
        )
    )
    image = QImage(700, 2520, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(0xFFFFFFFF)
    painter = QPainter(image)

    paint_masterlog(painter, QRectF(0.0, 0.0, 700.0, 2520.0), template, session)
    painter.end()

    assert any(
        image.pixelColor(x, y).name() != "#ffffff"
        for y in range(225, 375, 5)
        for x in range(15, 685, 5)
    )


def test_masterlog_renders_calcimetry_and_lba_columns(qapp) -> None:
    session = make_session_with_curves()
    assert session.current_well is not None
    session.current_well.cuttings.append(
        CuttingsSample(
            "sample",
            110.0,
            160.0,
            calcite_percent=65.0,
            dolomite_percent=20.0,
            lba_type_id="Oil show",
            lba_intensity=3,
            lba_color="yellow",
            lba_cut="Streaming",
        )
    )
    template = MasterlogTemplate(
        "analysis",
        "Sample analysis",
        depth_scale=500,
        header_height_mm=40.0,
        columns=[
            MasterlogColumnTemplate("calc", "Calcimetry", "calcimetry", 50.0),
            MasterlogColumnTemplate("lba", "LBA", "lba", 50.0),
        ],
    )
    image = QImage(800, 2520, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(0xFFFFFFFF)
    painter = QPainter(image)

    paint_masterlog(painter, QRectF(0.0, 0.0, 800.0, 2520.0), template, session)
    painter.end()

    assert image.pixelColor(100, 1000) != image.pixelColor(700, 100)


def test_masterlog_renders_nested_stratigraphy_lanes(qapp) -> None:
    session = make_session_with_curves()
    assert session.current_well is not None
    session.current_well.stratigraphy.extend(
        [
            StratigraphyInterval(
                "period", 100.0, 200.0, "K", "Cretaceous", "System / Period", "#7fc64e"
            ),
            StratigraphyInterval("stage", 120.0, 160.0, "K1a", "Albian", "Stage / Age", "#a6d96a"),
        ]
    )
    template = MasterlogTemplate(
        "stratigraphy",
        "Stratigraphy",
        depth_scale=500,
        header_height_mm=40.0,
        columns=[MasterlogColumnTemplate("strat", "Stratigraphy", "stratigraphy", 100.0)],
    )
    image = QImage(800, 2520, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(0xFFFFFFFF)
    painter = QPainter(image)

    paint_masterlog(painter, QRectF(0.0, 0.0, 800.0, 2520.0), template, session)
    painter.end()

    assert image.pixelColor(100, 1000) != image.pixelColor(700, 100)


def test_visible_lithology_intervals_excludes_non_intersecting_layers() -> None:
    intervals = (
        LithologyInterval("above", 0.0, 50.0, "sand"),
        LithologyInterval("inside", 100.0, 120.0, "sand"),
        LithologyInterval("below", 200.0, 250.0, "sand"),
    )

    assert visible_lithology_intervals(intervals, (90.0, 150.0)) == (intervals[1],)


def test_masterlog_renders_depth_symbol_in_bound_column(qapp, tmp_path) -> None:
    session = make_session_with_curves()
    template = MasterlogTemplate(
        "symbols",
        "Symbols",
        depth_scale=500,
        header_height_mm=40.0,
        columns=[MasterlogColumnTemplate("gas", "Gas", "curves", 40.0)],
    )
    session.project.masterlog_templates[template.template_id] = template
    source = tmp_path / "red.svg"
    source.write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"><rect width="10" height="10" fill="#ff0000"/></svg>',
        encoding="utf-8",
    )
    asset = create_svg_asset(source)
    session.image_assets[asset.asset_id] = asset
    from geoworkbench.project.masterlog_symbol_controller import MasterlogSymbolController

    MasterlogSymbolController(session).add(
        template.template_id,
        depth=150.0,
        column_id="gas",
        asset_ref=asset.asset_id,
        width_mm=8.0,
        height_mm=8.0,
    )
    image = QImage(400, 2520, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(0xFFFFFFFF)
    painter = QPainter(image)
    paint_masterlog(painter, QRectF(0.0, 0.0, 400.0, 2520.0), template, session)
    painter.end()

    color = image.pixelColor(200, 1520)
    assert color.red() > 200 and color.green() < 80 and color.blue() < 80


def test_masterlog_stretches_interval_symbol_across_depth_range(qapp, tmp_path) -> None:
    session = make_session_with_curves()
    template = MasterlogTemplate(
        "intervals",
        "Intervals",
        depth_scale=500,
        header_height_mm=40.0,
        columns=[MasterlogColumnTemplate("gas", "Gas", "curves", 40.0)],
    )
    session.project.masterlog_templates[template.template_id] = template
    source = tmp_path / "zone.svg"
    source.write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"><rect width="10" height="10" fill="#ff0000"/></svg>',
        encoding="utf-8",
    )
    asset = create_svg_asset(source)
    session.image_assets[asset.asset_id] = asset
    from geoworkbench.project.masterlog_symbol_controller import MasterlogSymbolController

    MasterlogSymbolController(session).add(
        template.template_id,
        depth=120.0,
        bottom_depth=180.0,
        anchor_type="interval",
        column_id="gas",
        asset_ref=asset.asset_id,
        width_mm=8.0,
        height_mm=8.0,
    )
    image = QImage(400, 2520, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(0xFFFFFFFF)
    painter = QPainter(image)
    paint_masterlog(painter, QRectF(0.0, 0.0, 400.0, 2520.0), template, session)
    painter.end()

    for y in (1000, 2000):
        color = image.pixelColor(200, y)
        assert color.red() > 200 and color.green() < 80 and color.blue() < 80


def test_masterlog_a4_page_ranges_follow_depth_scale() -> None:
    dataset = Dataset(
        "dataset-long",
        "Long log",
        DatasetKind.GTI,
        DepthDomain.MD,
        np.array([100.0, 200.0, 300.0, 400.0]),
    )
    session = ProjectSession()
    session.add_dataset(dataset, "Well")
    template = make_template()
    template.page_format = "A4"
    template.depth_scale = 500

    ranges = masterlog_page_ranges(template, session)

    assert ranges == ((100.0, 222.5), (222.5, 345.0), (345.0, 400.0))


def test_masterlog_page_ranges_use_actual_vertical_column_heading_height() -> None:
    dataset = Dataset(
        "dataset-vertical-heading",
        "Long log",
        DatasetKind.GTI,
        DepthDomain.MD,
        np.array([100.0, 400.0]),
    )
    session = ProjectSession()
    session.add_dataset(dataset, "Well")
    template = make_template()
    template.page_format = "A4"
    template.depth_scale = 500
    template.columns[0].properties["title_orientation"] = "vertical_bottom_to_top"

    assert masterlog_page_ranges(template, session)[0] == (100.0, 216.5)
    template.properties["orientation"] = "landscape"
    assert masterlog_page_ranges(template, session)[0] == (100.0, 173.0)


def test_roll_renderer_always_uses_portrait_page_orientation() -> None:
    template = make_template()
    template.properties["orientation"] = "landscape"

    assert _page_orientation(template) is QPageLayout.Orientation.Portrait


def test_masterlog_a4_pdf_contains_multiple_pages(qapp, tmp_path) -> None:
    dataset = Dataset(
        "dataset-long",
        "Long log",
        DatasetKind.GTI,
        DepthDomain.MD,
        np.linspace(100.0, 400.0, 301),
    )
    dataset.upsert_curve("TG", np.linspace(1.0, 100.0, 301))
    session = ProjectSession()
    session.add_dataset(dataset, "Well")
    template = make_template()
    template.page_format = "A4"
    target = tmp_path / "multipage.pdf"

    export_masterlog_pdf(template, session, target)

    payload = target.read_bytes()
    assert payload.startswith(b"%PDF")
    assert b"/Count 3" in payload


def test_masterlog_qpdfwriter_uses_same_multipage_renderer(qapp, tmp_path) -> None:
    dataset = Dataset(
        "dataset-printer",
        "Printer log",
        DatasetKind.GTI,
        DepthDomain.MD,
        np.linspace(100.0, 400.0, 301),
    )
    dataset.upsert_curve("TG", np.linspace(1.0, 100.0, 301))
    session = ProjectSession()
    session.add_dataset(dataset, "Well")
    template = make_template()
    template.page_format = "A4"
    target = tmp_path / "writer.pdf"
    writer = QPdfWriter(str(target))
    writer.setResolution(300)
    writer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
    writer.setPageOrientation(_page_orientation(template))
    writer.setPageMargins(
        QMarginsF(0.0, 0.0, 0.0, 0.0),
        QPageLayout.Unit.Millimeter,
    )

    render_masterlog_to_printer(writer, template, session)
    del writer

    payload = target.read_bytes()
    assert payload.startswith(b"%PDF")
    assert b"/Count 3" in payload


def test_masterlog_output_interval_changes_page_ranges_and_language(qapp, tmp_path) -> None:
    dataset = Dataset(
        "dataset-output",
        "Output log",
        DatasetKind.GTI,
        DepthDomain.MD,
        np.linspace(100.0, 400.0, 301),
    )
    session = ProjectSession()
    session.add_dataset(dataset, "Well")
    template = make_template()
    template.page_format = "A4"
    settings = MasterlogOutputSettings(150.0, 300.0, AppLanguage.EN)

    assert masterlog_page_ranges(template, session, settings) == (
        (150.0, 272.5),
        (272.5, 300.0),
    )
    target = tmp_path / "interval.pdf"
    export_masterlog_pdf(template, session, target, settings=settings)
    assert b"/Count 2" in target.read_bytes()

    with pytest.raises(MasterlogRenderError):
        masterlog_page_ranges(
            template,
            session,
            MasterlogOutputSettings(50.0, 300.0),
        )


def test_masterlog_custom_page_size_controls_pagination(qapp, tmp_path) -> None:
    session = make_session_with_curves()
    template = make_template()
    template.page_format = "custom"
    template.properties["custom_width_mm"] = 250.0
    template.properties["custom_height_mm"] = 200.0
    template.depth_scale = 500

    assert masterlog_page_ranges(template, session) == (
        (100.0, 174.0),
        (174.0, 200.0),
    )
    target = tmp_path / "custom.pdf"
    export_masterlog_pdf(template, session, target)
    assert b"/Count 2" in target.read_bytes()


def test_masterlog_orientation_controls_horizontal_column_groups() -> None:
    template = make_template()
    template.page_format = "A4"
    template.columns = [
        MasterlogColumnTemplate(f"column-{index}", f"Column {index}", "curves", 80.0)
        for index in range(3)
    ]

    portrait = masterlog_column_groups(template, 210.0)
    template.properties["orientation"] = "landscape"
    landscape = masterlog_column_groups(template, 297.0)

    assert [len(group) for group in portrait] == [2, 1]
    assert [len(group) for group in landscape] == [3]


def test_masterlog_pdf_combines_column_and_depth_pages(qapp, tmp_path) -> None:
    dataset = Dataset(
        "dataset-wide",
        "Wide log",
        DatasetKind.GTI,
        DepthDomain.MD,
        np.linspace(100.0, 300.0, 201),
    )
    session = ProjectSession()
    session.add_dataset(dataset, "Well")
    template = make_template()
    template.page_format = "A4"
    template.columns = [
        MasterlogColumnTemplate(f"column-{index}", f"Column {index}", "curves", 80.0)
        for index in range(3)
    ]
    target = tmp_path / "wide.pdf"

    export_masterlog_pdf(template, session, target)

    assert b"/Count 4" in target.read_bytes()


def test_masterlog_curve_bindings_resolve_vendor_descriptions_automatically() -> None:
    dataset = Dataset(
        "vendor-masterlog",
        "Vendor LAS",
        DatasetKind.GTI,
        DepthDomain.MD,
        np.array([100.0, 101.0, 102.0]),
    )

    def add_curve(curve_id: str, mnemonic: str, unit: str, description: str) -> None:
        metadata = CurveMetadata(
            curve_id=curve_id,
            original_mnemonic=mnemonic,
            canonical_mnemonic=mnemonic,
            unit=unit,
            description=description,
            source_dataset_id=dataset.dataset_id,
        )
        dataset.curves[curve_id] = CurveData(metadata, np.array([0.0, 1.0, 2.0]))

    add_curve("wob", "S202", "т", "Нагрузка на долото")
    add_curve("rop", "S106", "м/ч", "Скорость бурения (по глубине)")
    add_curve("dmc", "S107", "мин/м", "ДМК")
    add_curve("calcite", "LAB_CA", "%", "Кальцит CaCO3")
    add_curve("dolomite", "LAB_DO", "%", "Доломит CaMg(CO3)2")
    add_curve("methane", "GAS_1", "%", "Содержание метана")
    add_curve("total-gas", "GAS_SUM", "%", "Сумма газов")

    preset = next(
        item
        for item in BUILTIN_MASTERLOG_FORM_PRESETS
        if item.preset_id == "geological_geochemical_reference"
    )
    bindings = masterlog_curve_bindings(preset.template, dataset)

    assert bindings["WOB"] == "wob"
    assert bindings["ROP"] == "rop"
    assert bindings["DMC"] == "dmc"
    assert bindings["CACO3"] == "calcite"
    assert bindings["CAMG_CO3_2"] == "dolomite"
    assert bindings["C1"] == "methane"
    assert bindings["TG"] == "total-gas"


def test_masterlog_direct_renderer_paints_professional_annotation(qapp) -> None:
    from geoworkbench.project.annotation_controller import AnnotationController
    from geoworkbench.project.annotation_schema import (
        AnnotationAnchor,
        AnnotationKind,
        AnnotationStyle,
    )

    session = make_session_with_curves()
    AnnotationController(session).add_annotation(
        kind=AnnotationKind.COMMENT,
        anchor=AnnotationAnchor.DEPTH,
        text="Параметры раствора",
        track_id="gas",
        depth=150.0,
        x_fraction=0.1,
        offset_x=0.0,
        offset_y=0.0,
        width=100.0,
        height=50.0,
        style=AnnotationStyle(
            text_color="#ffffff",
            fill_color="#ff0000",
            fill_opacity=1.0,
            border_color="#ff0000",
            border_width=0.0,
            shadow=False,
            padding=2.0,
        ),
    )
    column = MasterlogColumnTemplate("gas", "Gas", "curves", 100.0, ["TG"])
    image = QImage(100, 100, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(0xFFFFFFFF)
    painter = QPainter(image)
    _paint_annotations(
        painter,
        [(column, QRectF(0.0, 0.0, 100.0, 100.0))],
        session,
        (100.0, 200.0),
        {},
    )
    painter.end()

    # A fixed pixel can land on an antialiased white glyph depending on the Qt
    # font rasterizer. The nearby fill must nevertheless contain saturated red.
    colors = [image.pixelColor(x, y) for x in range(12, 19) for y in range(52, 59)]
    assert max(color.red() for color in colors) > 220
    assert max(color.red() - max(color.green(), color.blue()) for color in colors) > 150


def test_masterlog_direct_renderer_skips_screen_only_annotation(qapp) -> None:
    from geoworkbench.project.annotation_controller import AnnotationController
    from geoworkbench.project.annotation_schema import (
        AnnotationAnchor,
        AnnotationKind,
        AnnotationStyle,
    )

    session = make_session_with_curves()
    AnnotationController(session).add_annotation(
        kind=AnnotationKind.COMMENT,
        anchor=AnnotationAnchor.DEPTH,
        text="Только экран",
        track_id="gas",
        depth=150.0,
        x_fraction=0.1,
        offset_x=0.0,
        offset_y=0.0,
        width=100.0,
        height=50.0,
        style=AnnotationStyle(fill_color="#ff0000", fill_opacity=1.0, shadow=False),
        print_enabled=False,
    )
    column = MasterlogColumnTemplate("gas", "Gas", "curves", 100.0, ["TG"])
    image = QImage(100, 100, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(0xFFFFFFFF)
    painter = QPainter(image)
    _paint_annotations(
        painter,
        [(column, QRectF(0.0, 0.0, 100.0, 100.0))],
        session,
        (100.0, 200.0),
        {},
    )
    painter.end()

    assert image.pixelColor(15, 55).name() == "#ffffff"


@pytest.mark.parametrize("language", [AppLanguage.RU, AppLanguage.KK, AppLanguage.EN])
def test_dense_a4_passport_preserves_complete_lba_descriptions(qapp, tmp_path, language):
    from tools.capture_a4_masterlog_control import build_header_template

    template = build_header_template()
    template.header_elements = [item for item in template.header_elements if item.element_type == "lba_legend"]
    target = tmp_path / "legend.pdf"
    writer = QPdfWriter(str(target))
    writer.setResolution(300)
    assert writer.setPageLayout(
        QPageLayout(QPageSize(QPageSize.PageSizeId.A4), QPageLayout.Orientation.Landscape, QMarginsF(10, 10, 10, 10)),
    )
    rect = QRectF(0, 0, writer.width(), writer.resolution() * 65 / 25.4)
    painter = QPainter(writer)
    try:
        masterlog_renderer.paint_masterlog_header(painter, rect, template, ProjectSession(), language=language)
    finally:
        painter.end()
    with fitz.open(target) as document:
        text = " ".join(document[0].get_text().split())
    for style in masterlog_renderer.LBA_TYPE_STYLES:
        assert f"{style.code} - {style.localized_name(language)}" in text
    for intensity in range(1, 6):
        assert f"{intensity} - {masterlog_renderer.lba_intensity_name(intensity, language)}" in text
