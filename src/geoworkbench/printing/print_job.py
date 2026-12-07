from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path

from PySide6.QtGui import QImageWriter

from geoworkbench.services.localization import AppLanguage
from geoworkbench.printing.page_settings import PrintPageSettings
from geoworkbench.printing.pagination import PrintPaginationSettings, PrintRangeMode


class PrintOutputFormat(StrEnum):
    PRINTER = "printer"
    PDF = "pdf"
    PNG = "png"
    JPEG = "jpeg"
    TIFF = "tiff"
    BMP = "bmp"
    WEBP = "webp"
    SVG = "svg"

    @property
    def is_file(self) -> bool:
        return self is not PrintOutputFormat.PRINTER

    @property
    def is_raster(self) -> bool:
        return self in {
            PrintOutputFormat.PNG,
            PrintOutputFormat.JPEG,
            PrintOutputFormat.TIFF,
            PrintOutputFormat.BMP,
            PrintOutputFormat.WEBP,
        }

    @property
    def suffix(self) -> str:
        return {
            PrintOutputFormat.PRINTER: "",
            PrintOutputFormat.PDF: ".pdf",
            PrintOutputFormat.PNG: ".png",
            PrintOutputFormat.JPEG: ".jpg",
            PrintOutputFormat.TIFF: ".tiff",
            PrintOutputFormat.BMP: ".bmp",
            PrintOutputFormat.WEBP: ".webp",
            PrintOutputFormat.SVG: ".svg",
        }[self]

    @property
    def qt_image_format(self) -> bytes:
        return {
            PrintOutputFormat.PNG: b"PNG",
            PrintOutputFormat.JPEG: b"JPEG",
            PrintOutputFormat.TIFF: b"TIFF",
            PrintOutputFormat.BMP: b"BMP",
            PrintOutputFormat.WEBP: b"WEBP",
        }.get(self, b"")

    @property
    def file_filter(self) -> str:
        return {
            PrintOutputFormat.PDF: "PDF (*.pdf)",
            PrintOutputFormat.PNG: "PNG (*.png)",
            PrintOutputFormat.JPEG: "JPEG (*.jpg *.jpeg)",
            PrintOutputFormat.TIFF: "TIFF (*.tif *.tiff)",
            PrintOutputFormat.BMP: "Bitmap (*.bmp)",
            PrintOutputFormat.WEBP: "WebP (*.webp)",
            PrintOutputFormat.SVG: "SVG (*.svg)",
            PrintOutputFormat.PRINTER: "",
        }[self]

    @property
    def accepted_suffixes(self) -> tuple[str, ...]:
        return {
            PrintOutputFormat.PRINTER: (),
            PrintOutputFormat.PDF: (".pdf",),
            PrintOutputFormat.PNG: (".png",),
            PrintOutputFormat.JPEG: (".jpg", ".jpeg", ".jfif"),
            PrintOutputFormat.TIFF: (".tif", ".tiff"),
            PrintOutputFormat.BMP: (".bmp",),
            PrintOutputFormat.WEBP: (".webp",),
            PrintOutputFormat.SVG: (".svg",),
        }[self]


class PrintHeaderPlacement(StrEnum):
    FIRST_PAGE = "first_page"
    EVERY_PAGE = "every_page"


@dataclass(frozen=True, slots=True)
class PrintTrackOption:
    """One visible tablet column offered in the print composition chooser."""

    track_id: str
    title: str
    include: bool = True
    grid_print: bool = True
    grid_x: bool = True
    grid_y: bool = True

    def __post_init__(self) -> None:
        if not isinstance(self.track_id, str) or not self.track_id.strip():
            raise ValueError("ID печатной колонки должен быть непустой строкой")
        if not isinstance(self.title, str) or not self.title.strip():
            raise ValueError("Название печатной колонки должно быть непустой строкой")
        for value in (self.include, self.grid_print, self.grid_x, self.grid_y):
            if not isinstance(value, bool):
                raise ValueError("Настройки печатной колонки должны быть логическими")


@dataclass(frozen=True, slots=True)
class PrintJobSettings:
    output_format: PrintOutputFormat = PrintOutputFormat.PDF
    page: PrintPageSettings = field(default_factory=PrintPageSettings)
    dpi: int = 300
    image_quality: int = 92
    target: Path | None = None
    pagination: PrintPaginationSettings = field(default_factory=PrintPaginationSettings)
    strict_unicode: bool = True
    header_template_id: str | None = None
    header_placement: PrintHeaderPlacement = PrintHeaderPlacement.FIRST_PAGE
    repeat_column_header_at_bottom: bool = True
    printer_name: str | None = None
    copy_count: int = 1
    included_track_ids: tuple[str, ...] | None = None
    grid_print_overrides: tuple[tuple[str, bool], ...] = ()
    # None: preserve every persisted print_enabled VALUE. Empty tuple: hide all
    # VALUE annotations for this one print job. Does not edit canvas objects.
    included_value_annotation_ids: tuple[str, ...] | None = None
    output_language: AppLanguage | None = None
    # Explicit per-job selection; never silently publish hidden source text.
    include_rock_description_appendix: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.include_rock_description_appendix, bool):
            raise ValueError("Rock description appendix must be a boolean selection")
        if self.output_language is not None and not isinstance(self.output_language, AppLanguage):
            raise ValueError("Язык отчёта должен быть RU, KK или EN")
        if isinstance(self.dpi, bool) or not isinstance(self.dpi, int) or not 72 <= self.dpi <= 600:
            raise ValueError("Разрешение должно быть от 72 до 600 DPI")
        if (
            isinstance(self.image_quality, bool)
            or not isinstance(self.image_quality, int)
            or not 1 <= self.image_quality <= 100
        ):
            raise ValueError("Качество изображения должно быть от 1 до 100")
        if not isinstance(self.strict_unicode, bool):
            raise ValueError("Unicode-проверка должна быть логическим значением")
        if self.header_template_id is not None:
            if not isinstance(self.header_template_id, str) or not self.header_template_id.strip():
                raise ValueError("ID печатной шапки должен быть непустой строкой")
        if not isinstance(self.header_placement, PrintHeaderPlacement):
            raise ValueError("Размещение печатной шапки задано некорректно")
        if not isinstance(self.repeat_column_header_at_bottom, bool):
            raise ValueError("Повтор шапки колонок должен быть логическим значением")
        if self.printer_name is not None:
            if not isinstance(self.printer_name, str) or not self.printer_name.strip():
                raise ValueError("Имя принтера должно быть непустой строкой")
        if (
            isinstance(self.copy_count, bool)
            or not isinstance(self.copy_count, int)
            or not 1 <= self.copy_count <= 999
        ):
            raise ValueError("Количество копий должно быть от 1 до 999")
        if self.included_track_ids is not None:
            if not isinstance(self.included_track_ids, tuple):
                raise ValueError("Список печатных колонок должен быть кортежем")
            if not self.included_track_ids:
                raise ValueError("Для печати должна быть выбрана хотя бы одна колонка")
            if any(
                not isinstance(track_id, str) or not track_id.strip()
                for track_id in self.included_track_ids
            ):
                raise ValueError("ID печатной колонки должен быть непустой строкой")
            if len(set(self.included_track_ids)) != len(self.included_track_ids):
                raise ValueError("Печатные колонки не должны повторяться")
        seen_overrides: set[str] = set()
        for override in self.grid_print_overrides:
            if not isinstance(override, tuple) or len(override) != 2:
                raise ValueError("Настройка печати сетки задана некорректно")
            track_id, enabled = override
            if not isinstance(track_id, str) or not track_id.strip():
                raise ValueError("ID сетки печатной колонки должен быть непустой строкой")
            if not isinstance(enabled, bool):
                raise ValueError("Флаг печати сетки должен быть логическим")
            if track_id in seen_overrides:
                raise ValueError("Настройки печати сетки не должны повторяться")
            seen_overrides.add(track_id)
        if self.included_value_annotation_ids is not None:
            ids = self.included_value_annotation_ids
            if not isinstance(ids, tuple) or any(
                not isinstance(item, str) or not item.strip() for item in ids
            ) or len(set(ids)) != len(ids):
                raise ValueError("Список печатных флажков содержит неверные или повторяющиеся ID")
        if self.output_format.is_file and self.target is None:
            raise ValueError("Для файлового экспорта необходимо выбрать путь")
        if not self.output_format.is_file and self.target is not None:
            raise ValueError("Для физического принтера путь к файлу не используется")

    def normalized_target(self) -> Path | None:
        if self.target is None:
            return None
        if self.target.suffix.casefold() in self.output_format.accepted_suffixes:
            return self.target
        return self.target.with_suffix(self.output_format.suffix)


@dataclass(frozen=True, slots=True)
class PrintExportPreferences:
    output_format: PrintOutputFormat = PrintOutputFormat.PRINTER
    dpi: int = 300
    image_quality: int = 92
    range_mode: PrintRangeMode = PrintRangeMode.CURRENT
    units_per_page: float = 50.0
    auto_units_per_page: bool = True
    overlap: float = 0.0
    custom_start: float | None = None
    custom_end: float | None = None
    show_page_numbers: bool = True
    show_page_range: bool = True
    header_placement: PrintHeaderPlacement = PrintHeaderPlacement.FIRST_PAGE
    repeat_column_header_at_bottom: bool = True
    header_template_id: str | None = None
    header_selection_explicit: bool = False
    printer_name: str | None = None
    copy_count: int = 1
    output_language: AppLanguage | None = None
    print_value_flags_enabled: bool = True

    def __post_init__(self) -> None:
        if not isinstance(self.print_value_flags_enabled, bool):
            raise ValueError("Value flag print preference must be a boolean")
        if self.output_language is not None and not isinstance(self.output_language, AppLanguage):
            raise ValueError("Язык отчёта должен быть RU, KK или EN")
        if isinstance(self.dpi, bool) or not isinstance(self.dpi, int) or not 72 <= self.dpi <= 600:
            raise ValueError("Разрешение должно быть от 72 до 600 DPI")
        if (
            isinstance(self.image_quality, bool)
            or not isinstance(self.image_quality, int)
            or not 1 <= self.image_quality <= 100
        ):
            raise ValueError("Качество изображения должно быть от 1 до 100")
        if not isinstance(self.repeat_column_header_at_bottom, bool):
            raise ValueError("Повтор шапки колонок должен быть логическим значением")
        if not isinstance(self.header_placement, PrintHeaderPlacement):
            raise ValueError("Размещение печатной шапки задано некорректно")
        if not isinstance(self.header_selection_explicit, bool):
            raise ValueError("Явный выбор печатной шапки должен быть логическим значением")
        if self.header_template_id is not None:
            if (
                not isinstance(self.header_template_id, str)
                or not self.header_template_id.strip()
            ):
                raise ValueError("ID печатной шапки должен быть непустой строкой")
            if not self.header_selection_explicit:
                raise ValueError(
                    "ID печатной шапки требует явного состояния выбора"
                )
        if self.printer_name is not None:
            if not isinstance(self.printer_name, str) or not self.printer_name.strip():
                raise ValueError("Имя принтера должно быть непустой строкой")
        if (
            isinstance(self.copy_count, bool)
            or not isinstance(self.copy_count, int)
            or not 1 <= self.copy_count <= 999
        ):
            raise ValueError("Количество копий должно быть от 1 до 999")
        PrintPaginationSettings(
            range_mode=self.range_mode,
            units_per_page=self.units_per_page,
            auto_units_per_page=self.auto_units_per_page,
            overlap=self.overlap,
            custom_start=self.custom_start,
            custom_end=self.custom_end,
            show_page_numbers=self.show_page_numbers,
            show_page_range=self.show_page_range,
        )


def available_output_formats() -> tuple[PrintOutputFormat, ...]:
    supported = {
        bytes(item.data()).decode("ascii", errors="ignore").casefold()
        for item in QImageWriter.supportedImageFormats()
    }
    result = [PrintOutputFormat.PRINTER, PrintOutputFormat.PDF, PrintOutputFormat.PNG]
    for item, aliases in (
        (PrintOutputFormat.JPEG, {"jpeg", "jpg", "jfif"}),
        (PrintOutputFormat.TIFF, {"tif", "tiff"}),
        (PrintOutputFormat.BMP, {"bmp"}),
        (PrintOutputFormat.WEBP, {"webp"}),
    ):
        if supported.intersection(aliases):
            result.append(item)
    result.append(PrintOutputFormat.SVG)
    return tuple(result)
