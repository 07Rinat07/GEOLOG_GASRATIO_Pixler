from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from math import isfinite
import re
from uuid import uuid4

from geoworkbench.domain.text_presentation import (
    normalize_text_orientation,
    normalize_text_vertical_position,
)
from geoworkbench.tablet.models import (
    MAX_TRACK_WIDTH,
    CurveStyle,
    TrackKind,
    XScale,
    minimum_width_for_track_kinds,
)
from geoworkbench.tablet.vertical_ruler import VerticalRulerTrackSettings


class FormAxisKind(StrEnum):
    DEPTH = "depth"
    TIME = "time"


class FormTemplateOrigin(StrEnum):
    FACTORY = "factory"
    USER = "user"


class FormPageOrientation(StrEnum):
    PORTRAIT = "portrait"
    LANDSCAPE = "landscape"


TOTAL_CALCIMETRY_PARAMETERS = frozenset(
    {"TOTAL_CARBONATE", "TOTAL_CALCIMETRY", "CARB_TOTAL"}
)


@dataclass(frozen=True, slots=True)
class ParameterBinding:
    binding_id: str
    canonical_parameter_id: str
    display_name: str
    source_mnemonic: str | None = None
    unit: str = ""
    visible: bool = True
    style: CurveStyle = field(default_factory=CurveStyle)
    x_scale: XScale = XScale.LINEAR
    x_min: float | None = None
    x_max: float | None = None
    header_text_color: str = "#0f172a"
    header_line_color: str | None = None

    def __post_init__(self) -> None:
        _require_id(self.binding_id, "binding_id")
        _require_id(self.canonical_parameter_id, "canonical_parameter_id")
        _require_text(self.display_name, "display_name", max_length=120)
        if self.source_mnemonic is not None:
            _require_text(self.source_mnemonic, "source_mnemonic", max_length=80)
        _require_text(self.unit, "unit", max_length=40, allow_empty=True)
        _validate_range(self.x_scale, self.x_min, self.x_max)
        _validate_color(self.header_text_color, "header_text_color")
        if self.header_line_color is not None:
            _validate_color(self.header_line_color, "header_line_color")

    @classmethod
    def create(
        cls,
        canonical_parameter_id: str,
        display_name: str,
        *,
        source_mnemonic: str | None = None,
        unit: str = "",
        style: CurveStyle | None = None,
        x_scale: XScale = XScale.LINEAR,
        x_min: float | None = None,
        x_max: float | None = None,
        header_text_color: str = "#0f172a",
        header_line_color: str | None = None,
    ) -> ParameterBinding:
        return cls(
            binding_id=str(uuid4()),
            canonical_parameter_id=canonical_parameter_id,
            display_name=display_name,
            source_mnemonic=source_mnemonic,
            unit=unit,
            style=style or CurveStyle(),
            x_scale=x_scale,
            x_min=x_min,
            x_max=x_max,
            header_text_color=header_text_color,
            header_line_color=header_line_color,
        )


@dataclass(slots=True)
class FormTrack:
    track_id: str
    title: str
    kind: TrackKind
    bindings: list[ParameterBinding] = field(default_factory=list)
    visible: bool = True
    locked: bool = False
    grid_x: bool = True
    grid_y: bool = True
    grid_major_divisions: int = 5
    grid_minor_divisions: int = 5
    grid_alpha: float = 0.2
    grid_print: bool = True
    show_x_scale: bool = True
    x_axis_label: str = ""
    title_orientation: str = "horizontal"
    title_position: str = "center"
    show_interval_labels: bool = False
    vertical_ruler: VerticalRulerTrackSettings = field(
        default_factory=VerticalRulerTrackSettings
    )
    lba_label_orientation: str = "vertical_bottom_to_top"
    calcimetry_label_orientation: str = "vertical_bottom_to_top"
    calcimetry_show_total: bool | None = None
    show_description_borders: bool = True

    def __post_init__(self) -> None:
        _require_id(self.track_id, "track_id")
        _require_text(self.title, "title", max_length=120)
        if not isinstance(self.kind, TrackKind):
            raise ValueError("kind должен использовать TrackKind")
        if not isinstance(self.visible, bool) or not isinstance(self.locked, bool):
            raise ValueError("visible и locked должны быть логическими")
        if not isinstance(self.grid_x, bool) or not isinstance(self.grid_y, bool):
            raise ValueError("grid_x и grid_y должны быть логическими")
        if not isinstance(self.grid_print, bool):
            raise ValueError("grid_print должен быть логическим")
        if not isinstance(self.show_x_scale, bool):
            raise ValueError("show_x_scale должен быть логическим")
        for value in (self.grid_major_divisions, self.grid_minor_divisions):
            if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= 20:
                raise ValueError("Деления сетки должны быть от 1 до 20")
        if isinstance(self.grid_alpha, bool) or not isinstance(self.grid_alpha, (int, float)):
            raise ValueError("grid_alpha должен быть числом")
        if not isfinite(self.grid_alpha) or not 0.0 <= self.grid_alpha <= 1.0:
            raise ValueError("grid_alpha должен быть от 0 до 1")
        _require_text(self.x_axis_label, "x_axis_label", max_length=100, allow_empty=True)
        self.title_orientation = normalize_text_orientation(self.title_orientation)
        self.title_position = normalize_text_vertical_position(self.title_position)
        self.lba_label_orientation = normalize_text_orientation(
            self.lba_label_orientation
        )
        self.calcimetry_label_orientation = normalize_text_orientation(
            self.calcimetry_label_orientation
        )
        if self.calcimetry_show_total is not None and not isinstance(
            self.calcimetry_show_total, bool
        ):
            raise ValueError("calcimetry_show_total должен быть логическим или null")
        if not isinstance(self.show_interval_labels, bool):
            raise ValueError("show_interval_labels должен быть логическим")
        if not isinstance(self.show_description_borders, bool):
            raise ValueError("show_description_borders должен быть логическим")
        if not isinstance(self.vertical_ruler, VerticalRulerTrackSettings):
            raise ValueError(
                "Настройки внутренней вертикальной шкалы имеют неверный тип"
            )
        _ensure_unique([item.binding_id for item in self.bindings], "binding_id")

    @classmethod
    def create(
        cls,
        title: str,
        kind: TrackKind,
        *,
        bindings: list[ParameterBinding] | None = None,
        visible: bool = True,
        locked: bool = False,
        grid_x: bool = True,
        grid_y: bool = True,
        grid_major_divisions: int = 5,
        grid_minor_divisions: int = 5,
        grid_alpha: float = 0.2,
        grid_print: bool = True,
        show_x_scale: bool = True,
        x_axis_label: str = "",
        title_orientation: str = "horizontal",
        title_position: str = "center",
        show_interval_labels: bool = False,
        lba_label_orientation: str = "vertical_bottom_to_top",
        calcimetry_label_orientation: str = "vertical_bottom_to_top",
        calcimetry_show_total: bool | None = None,
        show_description_borders: bool = True,
        vertical_ruler: VerticalRulerTrackSettings | None = None,
    ) -> FormTrack:
        return cls(
            track_id=str(uuid4()),
            title=title,
            kind=kind,
            bindings=list(bindings or []),
            visible=visible,
            locked=locked,
            grid_x=grid_x,
            grid_y=grid_y,
            grid_major_divisions=grid_major_divisions,
            grid_minor_divisions=grid_minor_divisions,
            grid_alpha=grid_alpha,
            grid_print=grid_print,
            show_x_scale=show_x_scale,
            x_axis_label=x_axis_label,
            title_orientation=title_orientation,
            title_position=title_position,
            show_interval_labels=show_interval_labels,
            lba_label_orientation=lba_label_orientation,
            calcimetry_label_orientation=calcimetry_label_orientation,
            calcimetry_show_total=calcimetry_show_total,
            show_description_borders=show_description_borders,
            vertical_ruler=vertical_ruler or VerticalRulerTrackSettings(),
        )

    def add_binding(self, binding: ParameterBinding, index: int | None = None) -> None:
        if any(item.binding_id == binding.binding_id for item in self.bindings):
            raise ValueError(f"Привязка уже существует: {binding.binding_id}")
        if index is None:
            self.bindings.append(binding)
        else:
            self.bindings.insert(max(0, min(index, len(self.bindings))), binding)

    def remove_binding(self, binding_id: str) -> ParameterBinding:
        for index, binding in enumerate(self.bindings):
            if binding.binding_id == binding_id:
                return self.bindings.pop(index)
        raise KeyError(binding_id)


@dataclass(slots=True)
class FormColumn:
    column_id: str
    title: str
    width: int = 260
    visible: bool = True
    locked: bool = False
    tracks: list[FormTrack] = field(default_factory=list)
    group_title: str = ""
    title_orientation: str = "horizontal"
    title_position: str = "center"

    def __post_init__(self) -> None:
        _require_id(self.column_id, "column_id")
        _require_text(self.title, "title", max_length=120)
        _require_text(self.group_title, "group_title", max_length=120, allow_empty=True)
        self.title_orientation = normalize_text_orientation(self.title_orientation)
        self.title_position = normalize_text_vertical_position(self.title_position)
        if isinstance(self.width, bool) or not isinstance(self.width, int):
            raise ValueError("width должен быть целым числом")
        minimum = minimum_width_for_track_kinds(track.kind for track in self.tracks)
        if not minimum <= self.width <= MAX_TRACK_WIDTH:
            raise ValueError(f"Ширина колонки должна быть от {minimum} до {MAX_TRACK_WIDTH} px")
        if not isinstance(self.visible, bool) or not isinstance(self.locked, bool):
            raise ValueError("visible и locked должны быть логическими")
        _ensure_unique([track.track_id for track in self.tracks], "track_id")

    @classmethod
    def create(
        cls,
        title: str,
        *,
        group_title: str = "",
        width: int = 260,
        visible: bool = True,
        locked: bool = False,
        tracks: list[FormTrack] | None = None,
        title_orientation: str = "horizontal",
        title_position: str = "center",
    ) -> FormColumn:
        return cls(
            column_id=str(uuid4()),
            title=title,
            group_title=group_title,
            width=width,
            visible=visible,
            locked=locked,
            tracks=list(tracks or []),
            title_orientation=title_orientation,
            title_position=title_position,
        )

    def add_track(self, track: FormTrack, index: int | None = None) -> None:
        if any(item.track_id == track.track_id for item in self.tracks):
            raise ValueError(f"Дорожка уже существует: {track.track_id}")
        if index is None:
            self.tracks.append(track)
        else:
            self.tracks.insert(max(0, min(index, len(self.tracks))), track)

    def remove_track(self, track_id: str) -> FormTrack:
        for index, track in enumerate(self.tracks):
            if track.track_id == track_id:
                return self.tracks.pop(index)
        raise KeyError(track_id)


@dataclass(slots=True)
class FormDocument:
    form_id: str
    name: str
    axis_kind: FormAxisKind
    columns: list[FormColumn] = field(default_factory=list)
    description: str = ""
    origin: FormTemplateOrigin = FormTemplateOrigin.USER
    read_only: bool = False
    style_id: str = "default-screen"
    print_header_template_id: str | None = None
    print_header_template_ids: dict[str, str] = field(default_factory=dict)
    preferred_page_orientation: FormPageOrientation = FormPageOrientation.PORTRAIT
    source_dataset_id: str | None = None
    source_index_id: str | None = None
    visible_axis_top: float | None = None
    visible_axis_bottom: float | None = None
    revision: int = 1
    family_id: str = ""
    authored_language: str | None = None

    def __post_init__(self) -> None:
        _require_id(self.form_id, "form_id")
        if not self.family_id:
            self.family_id = self.form_id
        _require_id(self.family_id, "family_id")
        _require_text(self.name, "name", max_length=160)
        _require_text(self.description, "description", max_length=2000, allow_empty=True)
        _require_id(self.style_id, "style_id")
        if self.print_header_template_id is not None:
            _require_id(self.print_header_template_id, "print_header_template_id")
        try:
            self.preferred_page_orientation = FormPageOrientation(
                str(getattr(self.preferred_page_orientation, "value", self.preferred_page_orientation))
            )
        except ValueError as exc:
            raise ValueError(
                "preferred_page_orientation поддерживает только portrait и landscape"
            ) from exc
        if not isinstance(self.print_header_template_ids, dict):
            raise ValueError("print_header_template_ids должен быть словарём")
        for orientation, template_id in self.print_header_template_ids.items():
            if orientation not in {"portrait", "landscape"}:
                raise ValueError(
                    "print_header_template_ids поддерживает только portrait и landscape"
                )
            _require_id(template_id, f"print_header_template_ids[{orientation}]")
        if self.source_dataset_id is not None:
            _require_id(self.source_dataset_id, "source_dataset_id")
        if self.source_index_id is not None:
            _require_id(self.source_index_id, "source_index_id")
        if (
            isinstance(self.revision, bool)
            or not isinstance(self.revision, int)
            or self.revision < 1
        ):
            raise ValueError("revision должен быть положительным целым числом")
        _validate_optional_interval(self.visible_axis_top, self.visible_axis_bottom)
        if not isinstance(self.axis_kind, FormAxisKind):
            raise ValueError("axis_kind должен использовать FormAxisKind")
        if not isinstance(self.origin, FormTemplateOrigin):
            raise ValueError("origin должен использовать FormTemplateOrigin")
        if self.origin is FormTemplateOrigin.FACTORY and not self.read_only:
            raise ValueError("Заводская форма должна быть read_only")
        _ensure_unique([column.column_id for column in self.columns], "column_id")
        self.validate()

    @classmethod
    def create(
        cls,
        name: str,
        axis_kind: FormAxisKind,
        *,
        description: str = "",
        preferred_page_orientation: FormPageOrientation = FormPageOrientation.PORTRAIT,
        authored_language: str | None = None,
    ) -> FormDocument:
        form_id = str(uuid4())
        return cls(
            form_id=form_id,
            family_id=form_id,
            name=name,
            axis_kind=axis_kind,
            description=description,
            preferred_page_orientation=preferred_page_orientation,
            authored_language=authored_language,
        )

    def validate(self) -> None:
        # Unknown language on legacy/user forms is intentional: never infer
        # authored column captions from the current interface locale.
        if self.authored_language is not None and self.authored_language not in {"ru", "kk", "en"}:
            raise ValueError("Form authored language must be ru, kk, en, or unspecified")
        track_ids: list[str] = []
        binding_ids: list[str] = []
        for column in self.columns:
            for track in column.tracks:
                track.__post_init__()
            column.__post_init__()
            track_ids.extend(track.track_id for track in column.tracks)
            for track in column.tracks:
                binding_ids.extend(binding.binding_id for binding in track.bindings)
        _ensure_unique(track_ids, "track_id")
        _ensure_unique(binding_ids, "binding_id")
        axis_kinds = {
            track.kind
            for column in self.columns
            for track in column.tracks
            if track.kind is TrackKind.DEPTH
        }
        if len(axis_kinds) > 1:
            raise ValueError("Форма содержит несколько несовместимых вертикальных осей")

    def add_column(self, column: FormColumn, index: int | None = None) -> None:
        if self.read_only:
            raise PermissionError("Заводскую форму нельзя изменять")
        if any(item.column_id == column.column_id for item in self.columns):
            raise ValueError(f"Колонка уже существует: {column.column_id}")
        if index is None:
            self.columns.append(column)
        else:
            self.columns.insert(max(0, min(index, len(self.columns))), column)
        self.validate()

    def remove_column(self, column_id: str) -> FormColumn:
        if self.read_only:
            raise PermissionError("Заводскую форму нельзя изменять")
        for index, column in enumerate(self.columns):
            if column.column_id == column_id:
                return self.columns.pop(index)
        raise KeyError(column_id)

    def move_column(self, column_id: str, target_index: int) -> None:
        if self.read_only:
            raise PermissionError("Заводскую форму нельзя изменять")
        column = self.remove_column(column_id)
        self.columns.insert(max(0, min(target_index, len(self.columns))), column)

    def editable_copy(
        self, *, name: str | None = None, header_families: Mapping[str, str | None] | None = None,
    ) -> FormDocument:
        return self._editable_copy(name, None, self.authored_language, header_families or {})

    def _editable_copy(
        self, name: str | None, family_id: str | None, language: str | None,
        header_families: Mapping[str, str | None],
    ) -> FormDocument:
        from copy import deepcopy

        clone = deepcopy(self)
        clone.form_id = str(uuid4())
        clone.family_id = clone.form_id if family_id is None else family_id
        clone.authored_language = language

        def compatible(header: str) -> bool:
            # User headers have opaque IDs; use their explicit catalog family,
            # not a guessed name or suffix. Unscoped legacy links remain valid.
            family = header_families.get(header)
            if family is not None and family != clone.family_id:
                return False
            # A localized factory link selects a specific family during printing.
            if not header.startswith("factory-header:") or ":family:" not in header:
                return True
            return header.endswith(f":lang:{language}:family:{clone.family_id}")

        clone.print_header_template_ids = {
            key: value for key, value in clone.print_header_template_ids.items()
            if compatible(value)
        }
        if clone.print_header_template_id and not compatible(clone.print_header_template_id):
            clone.print_header_template_id = None
        clone.name = name or f"{self.name} — копия"
        clone.origin = FormTemplateOrigin.USER
        clone.read_only = False
        clone.revision = 1
        return clone

    def editable_variant_copy(
        self, *, name: str, family_id: str, authored_language: str,
        orientation: FormPageOrientation | None = None,
        header_families: Mapping[str, str | None] | None = None,
    ) -> FormDocument:
        """Create an independent user variant, preserving authored contents.

        The caller explicitly declares the language; this does not translate
        labels or modify bindings. User authors can edit the detached copy.
        """
        clone = self._editable_copy(name, family_id, authored_language, header_families or {})
        if orientation is not None:
            clone.preferred_page_orientation = orientation
            clone.print_header_template_id = clone.print_header_for_orientation(orientation.value)
        clone.__post_init__()
        return clone

    def print_header_for_orientation(self, orientation: str) -> str | None:
        """Return the paired print header without losing legacy fallback."""

        normalized = str(getattr(orientation, "value", orientation)).strip().casefold()
        return self.print_header_template_ids.get(normalized, self.print_header_template_id)


def _require_id(value: str, name: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} должен быть непустой строкой")
    if len(value) > 160 or not re.fullmatch(r"[\w.:-]+", value, flags=re.UNICODE):
        raise ValueError(f"{name} содержит недопустимые символы")


def _require_text(value: str, name: str, *, max_length: int, allow_empty: bool = False) -> None:
    if not isinstance(value, str):
        raise ValueError(f"{name} должен быть строкой")
    if not allow_empty and not value.strip():
        raise ValueError(f"{name} должен быть непустой строкой")
    if len(value) > max_length:
        raise ValueError(f"{name} не должен превышать {max_length} символов")


def _ensure_unique(values: list[str], name: str) -> None:
    if len(values) != len(set(values)):
        raise ValueError(f"Обнаружены повторяющиеся {name}")


def _validate_range(scale: XScale, minimum: float | None, maximum: float | None) -> None:
    if (minimum is None) != (maximum is None):
        raise ValueError("Минимум и максимум должны задаваться вместе")
    if minimum is None or maximum is None:
        return
    if not isfinite(minimum) or not isfinite(maximum) or minimum >= maximum:
        raise ValueError("Некорректный диапазон параметра")
    if scale is XScale.LOGARITHMIC and minimum <= 0:
        raise ValueError("Логарифмический диапазон должен быть положительным")


def _validate_color(value: str, name: str) -> None:
    if not isinstance(value, str) or not re.fullmatch(r"#[0-9A-Fa-f]{6}", value):
        raise ValueError(f"{name} должен быть в формате #RRGGBB")


def _validate_optional_interval(top: float | None, bottom: float | None) -> None:
    if (top is None) != (bottom is None):
        raise ValueError("Границы видимого интервала должны задаваться вместе")
    if top is None or bottom is None:
        return
    if isinstance(top, bool) or isinstance(bottom, bool):
        raise ValueError("Границы видимого интервала должны быть числами")
    if not isinstance(top, (int, float)) or not isinstance(bottom, (int, float)):
        raise ValueError("Границы видимого интервала должны быть числами")
    if not isfinite(float(top)) or not isfinite(float(bottom)) or float(top) == float(bottom):
        raise ValueError("Некорректный видимый интервал формы")
