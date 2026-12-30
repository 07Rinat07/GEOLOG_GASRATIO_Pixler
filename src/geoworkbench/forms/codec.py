from __future__ import annotations

from copy import deepcopy
from math import isfinite
from typing import Any

from geoworkbench.forms.models import (
    FormAxisKind,
    FormColumn,
    FormDocument,
    FormPageOrientation,
    FormTemplateOrigin,
    FormTrack,
    ParameterBinding,
)
from geoworkbench.tablet.models import (
    COMPACT_TRACK_KINDS,
    CurveLineStyle,
    CurveStyle,
    TrackKind,
    XScale,
    compact_track_title_orientation,
    compact_track_title_position,
    compact_track_width,
)
from geoworkbench.tablet.vertical_ruler import (
    VerticalRulerMode,
    VerticalRulerTrackSettings,
)


FORM_SCHEMA_VERSION = 21


class FormFormatError(ValueError):
    """Raised when a form template cannot be decoded safely."""


def form_to_dict(form: FormDocument) -> dict[str, Any]:
    form.validate()
    return {
        "schema_version": FORM_SCHEMA_VERSION,
        "form_id": form.form_id,
        "family_id": form.family_id,
        "authored_language": form.authored_language,
        "name": form.name,
        "description": form.description,
        "axis_kind": form.axis_kind.value,
        "origin": form.origin.value,
        "read_only": form.read_only,
        "style_id": form.style_id,
        "print_header_template_id": form.print_header_template_id,
        "print_header_template_ids": dict(form.print_header_template_ids),
        "preferred_page_orientation": form.preferred_page_orientation.value,
        "source_dataset_id": form.source_dataset_id,
        "source_index_id": form.source_index_id,
        "visible_axis_top": form.visible_axis_top,
        "visible_axis_bottom": form.visible_axis_bottom,
        "revision": form.revision,
        "columns": [
            {
                "column_id": column.column_id,
                "title": column.title,
                "group_title": column.group_title,
                "title_orientation": column.title_orientation,
                "title_position": column.title_position,
                "width": column.width,
                "visible": column.visible,
                "locked": column.locked,
                "tracks": [
                    {
                        "track_id": track.track_id,
                        "title": track.title,
                        "kind": track.kind.value,
                        "visible": track.visible,
                        "locked": track.locked,
                        "grid_x": track.grid_x,
                        "grid_y": track.grid_y,
                        "grid_major_divisions": track.grid_major_divisions,
                        "grid_minor_divisions": track.grid_minor_divisions,
                        "grid_alpha": track.grid_alpha,
                        "grid_print": track.grid_print,
                        "show_x_scale": track.show_x_scale,
                        "x_axis_label": track.x_axis_label,
                        "title_orientation": track.title_orientation,
                        "title_position": track.title_position,
                        "show_interval_labels": track.show_interval_labels,
                        "lba_label_orientation": track.lba_label_orientation,
                        "calcimetry_label_orientation": track.calcimetry_label_orientation,
                        "calcimetry_show_total": track.calcimetry_show_total,
                        "show_description_borders": track.show_description_borders,
                        "vertical_ruler": {
                            "mode": track.vertical_ruler.mode.value,
                            "label_every_major": track.vertical_ruler.label_every_major,
                            "major_tick_every": track.vertical_ruler.major_tick_every,
                            "minor_tick_every": track.vertical_ruler.minor_tick_every,
                        },
                        "bindings": [_binding_to_dict(binding) for binding in track.bindings],
                    }
                    for track in column.tracks
                ],
            }
            for column in form.columns
        ],
    }


def form_from_dict(data: object) -> FormDocument:
    if not isinstance(data, dict):
        raise FormFormatError("Форма должна быть JSON-объектом")
    migrated = _migrate_form(data)
    try:
        columns = [_column_from_dict(item) for item in _list(migrated, "columns")]
        return FormDocument(
            form_id=_string(migrated, "form_id"),
            family_id=_string(migrated, "family_id"),
            authored_language=_optional_string(migrated, "authored_language"),
            name=_string(migrated, "name"),
            description=_string(migrated, "description", allow_empty=True, default=""),
            axis_kind=FormAxisKind(_string(migrated, "axis_kind")),
            origin=FormTemplateOrigin(
                _string(migrated, "origin", default=FormTemplateOrigin.USER.value)
            ),
            read_only=_boolean(migrated, "read_only", default=False),
            style_id=_string(migrated, "style_id", default="default-screen"),
            print_header_template_id=_optional_string(migrated, "print_header_template_id"),
            print_header_template_ids=_string_mapping(migrated, "print_header_template_ids"),
            preferred_page_orientation=FormPageOrientation(
                _string(
                    migrated,
                    "preferred_page_orientation",
                    default=FormPageOrientation.PORTRAIT.value,
                )
            ),
            source_dataset_id=_optional_string(migrated, "source_dataset_id"),
            source_index_id=_optional_string(migrated, "source_index_id"),
            visible_axis_top=_optional_number(migrated, "visible_axis_top"),
            visible_axis_bottom=_optional_number(migrated, "visible_axis_bottom"),
            revision=_integer(migrated, "revision", default=1),
            columns=columns,
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise FormFormatError("Некорректная структура формы") from exc


def _binding_to_dict(binding: ParameterBinding) -> dict[str, Any]:
    return {
        "binding_id": binding.binding_id,
        "canonical_parameter_id": binding.canonical_parameter_id,
        "display_name": binding.display_name,
        "source_mnemonic": binding.source_mnemonic,
        "unit": binding.unit,
        "visible": binding.visible,
        "style": {
            "color": binding.style.color,
            "width": binding.style.width,
            "line_style": binding.style.line_style.value,
        },
        "x_scale": binding.x_scale.value,
        "x_min": binding.x_min,
        "x_max": binding.x_max,
        "header_text_color": binding.header_text_color,
        "header_line_color": binding.header_line_color,
    }


def _binding_from_dict(data: object) -> ParameterBinding:
    if not isinstance(data, dict):
        raise TypeError("Привязка должна быть JSON-объектом")
    style = data.get("style", {})
    if not isinstance(style, dict):
        raise TypeError("style должен быть JSON-объектом")
    x_scale = XScale(_string(data, "x_scale", default=XScale.LINEAR.value))
    x_min, x_max = _normalized_range(
        x_scale,
        _optional_number(data, "x_min"),
        _optional_number(data, "x_max"),
    )
    return ParameterBinding(
        binding_id=_string(data, "binding_id"),
        canonical_parameter_id=_string(data, "canonical_parameter_id"),
        display_name=_string(data, "display_name"),
        source_mnemonic=_optional_string(data, "source_mnemonic"),
        unit=_string(data, "unit", allow_empty=True, default=""),
        visible=_boolean(data, "visible", default=True),
        style=CurveStyle(
            color=str(style.get("color", "#2563eb")),
            width=float(style.get("width", 1.5)),
            line_style=CurveLineStyle(str(style.get("line_style", "solid"))),
        ),
        x_scale=x_scale,
        x_min=x_min,
        x_max=x_max,
        header_text_color=_string(data, "header_text_color", default="#0f172a"),
        header_line_color=_optional_string(data, "header_line_color"),
    )


def _normalized_range(
    scale: XScale, minimum: float | None, maximum: float | None
) -> tuple[float | None, float | None]:
    """Repair legacy/manual curve ranges without blocking the form manager.

    Old user forms and sensor catalogs can contain one missing bound, equal
    placeholders (``0 .. 0``), reversed limits, or non-finite values.  These
    records are recoverable: reversed finite limits are ordered, while ranges
    that cannot be plotted safely fall back to autoscale.
    """

    if minimum is None or maximum is None:
        return None, None
    if not isfinite(minimum) or not isfinite(maximum):
        return None, None
    low, high = sorted((float(minimum), float(maximum)))
    if low == high:
        return None, None
    if scale is XScale.LOGARITHMIC and low <= 0:
        return None, None
    return low, high


def _track_from_dict(data: object) -> FormTrack:
    if not isinstance(data, dict):
        raise TypeError("Дорожка должна быть JSON-объектом")
    return FormTrack(
        track_id=_string(data, "track_id"),
        title=_string(data, "title"),
        kind=TrackKind(_string(data, "kind")),
        visible=_boolean(data, "visible", default=True),
        locked=_boolean(data, "locked", default=False),
        grid_x=_boolean(data, "grid_x", default=True),
        grid_y=_boolean(data, "grid_y", default=True),
        grid_major_divisions=_integer(data, "grid_major_divisions", default=5),
        grid_minor_divisions=_integer(data, "grid_minor_divisions", default=5),
        grid_alpha=float(_number(data, "grid_alpha", default=0.2)),
        grid_print=_boolean(data, "grid_print", default=True),
        show_x_scale=_boolean(data, "show_x_scale", default=True),
        x_axis_label=_string(data, "x_axis_label", allow_empty=True, default=""),
        title_orientation=_string(data, "title_orientation", default="horizontal"),
        title_position=_string(data, "title_position", default="center"),
        show_interval_labels=_boolean(data, "show_interval_labels", default=False),
        lba_label_orientation=_string(
            data,
            "lba_label_orientation",
            default="vertical_bottom_to_top",
        ),
        calcimetry_label_orientation=_string(
            data,
            "calcimetry_label_orientation",
            default="vertical_bottom_to_top",
        ),
        calcimetry_show_total=_optional_boolean(data, "calcimetry_show_total"),
        show_description_borders=_boolean(data, "show_description_borders", default=True),
        vertical_ruler=_vertical_ruler_from_dict(data.get("vertical_ruler")),
        bindings=[_binding_from_dict(item) for item in _list(data, "bindings", default=[])],
    )


def _vertical_ruler_from_dict(data: object) -> VerticalRulerTrackSettings:
    if data is None:
        return VerticalRulerTrackSettings()
    if not isinstance(data, dict):
        raise TypeError("vertical_ruler должен быть JSON-объектом")
    return VerticalRulerTrackSettings(
        mode=VerticalRulerMode(
            _string(data, "mode", default=VerticalRulerMode.AUTOMATIC.value)
        ),
        label_every_major=_integer(data, "label_every_major", default=1),
        major_tick_every=_integer(data, "major_tick_every", default=1),
        minor_tick_every=_integer(data, "minor_tick_every", default=1),
    )


def _column_from_dict(data: object) -> FormColumn:
    if not isinstance(data, dict):
        raise TypeError("Колонка должна быть JSON-объектом")
    return FormColumn(
        column_id=_string(data, "column_id"),
        title=_string(data, "title"),
        group_title=_string(data, "group_title", allow_empty=True, default=""),
        title_orientation=_string(data, "title_orientation", default="horizontal"),
        title_position=_string(data, "title_position", default="center"),
        width=int(_number(data, "width", default=260)),
        visible=_boolean(data, "visible", default=True),
        locked=_boolean(data, "locked", default=False),
        tracks=[_track_from_dict(item) for item in _list(data, "tracks", default=[])],
    )


def _migrate_form(data: dict[str, Any]) -> dict[str, Any]:
    version = data.get("schema_version", 0)
    if version == FORM_SCHEMA_VERSION:
        return data
    if version not in (0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20):
        raise FormFormatError("Неподдерживаемая версия схемы формы")
    migrated = deepcopy(data)
    if version == 20:
        migrated.setdefault("authored_language", None)
        migrated["schema_version"] = FORM_SCHEMA_VERSION
        return migrated
    if version == 0:
        migrated.setdefault("description", "")
        migrated.setdefault("origin", FormTemplateOrigin.USER.value)
        migrated.setdefault("read_only", False)
        migrated.setdefault("style_id", "default-screen")
        migrated.setdefault("print_header_template_id", None)
        migrated.setdefault("columns", [])
    columns = migrated.get("columns")
    if isinstance(columns, list):
        for column in columns:
            if not isinstance(column, dict):
                continue
            column.setdefault("title_orientation", "horizontal")
            column.setdefault("title_position", "center")
            tracks = column.get("tracks")
            if isinstance(tracks, list):
                for track in tracks:
                    if isinstance(track, dict):
                        track.setdefault("title_orientation", "horizontal")
                        track.setdefault("title_position", "center")
                        track.setdefault("show_interval_labels", False)
                        track.setdefault(
                            "lba_label_orientation", "vertical_bottom_to_top"
                        )
                        track.setdefault(
                            "calcimetry_label_orientation", "vertical_bottom_to_top"
                        )
                        track.setdefault("show_description_borders", True)
                        track.setdefault("show_x_scale", True)
                        track.setdefault("grid_major_divisions", 5)
                        track.setdefault("grid_minor_divisions", 5)
                        track.setdefault("grid_print", True)
                        track.setdefault(
                            "vertical_ruler",
                            {
                                "mode": VerticalRulerMode.AUTOMATIC.value,
                                "label_every_major": 1,
                                "major_tick_every": 1,
                                "minor_tick_every": 1,
                            },
                        )
                        bindings = track.get("bindings")
                        if isinstance(bindings, list):
                            for binding in bindings:
                                if isinstance(binding, dict):
                                    binding.setdefault("header_text_color", "#0f172a")
                                    binding.setdefault("header_line_color", None)
    if version <= 7 and isinstance(columns, list):
        for column in columns:
            if not isinstance(column, dict):
                continue
            tracks = column.get("tracks")
            if not isinstance(tracks, list) or not tracks:
                continue
            kinds: list[TrackKind] = []
            for track in tracks:
                if not isinstance(track, dict):
                    continue
                try:
                    kinds.append(TrackKind(str(track.get("kind", "curve"))))
                except ValueError:
                    kinds = []
                    break
            if kinds and all(kind in COMPACT_TRACK_KINDS for kind in kinds):
                raw_width = column.get("width", 260)
                if isinstance(raw_width, int) and not isinstance(raw_width, bool):
                    column["width"] = compact_track_width(kinds[0], raw_width)

    if version <= 8 and isinstance(columns, list):
        # Version 9 establishes a safe linear default for every persisted form.
        # Existing forms may contain logarithmic gas bindings where valid LAS
        # zeroes were rendered as gaps.  Migrate those defaults once, while the
        # user can still explicitly select a logarithmic scale afterwards.
        for column in columns:
            if not isinstance(column, dict):
                continue
            tracks = column.get("tracks")
            if not isinstance(tracks, list):
                continue
            for track in tracks:
                if not isinstance(track, dict):
                    continue
                bindings = track.get("bindings")
                if not isinstance(bindings, list):
                    continue
                for binding in bindings:
                    if isinstance(binding, dict):
                        _migrate_binding_to_linear_default(binding)

    if version <= 10 and isinstance(columns, list):
        # Compact geology/reference captions now use one canonical +90°
        # top-to-bottom direction.  Rewrite legacy horizontal and reversed
        # vertical values together so old forms cannot mix directions.
        for column in columns:
            if not isinstance(column, dict):
                continue
            tracks = column.get("tracks")
            if not isinstance(tracks, list):
                continue
            desired_orientations: list[str] = []
            desired_positions: list[str] = []
            for track in tracks:
                if not isinstance(track, dict):
                    continue
                try:
                    kind = TrackKind(str(track.get("kind", TrackKind.CURVE.value)))
                except ValueError:
                    continue
                if kind not in COMPACT_TRACK_KINDS:
                    continue
                orientation = compact_track_title_orientation(kind)
                position = compact_track_title_position(kind)
                track["title_orientation"] = orientation
                track.setdefault("title_position", position)
                desired_orientations.append(orientation)
                desired_positions.append(position)
            if desired_orientations and len(set(desired_orientations)) == 1:
                column["title_orientation"] = desired_orientations[0]
                column.setdefault("title_position", desired_positions[0])

    migrated.setdefault("family_id", migrated.get("form_id"))
    migrated.setdefault("authored_language", None)
    migrated.setdefault("source_dataset_id", None)
    migrated.setdefault("source_index_id", None)
    migrated.setdefault("print_header_template_ids", {})
    migrated.setdefault(
        "preferred_page_orientation", FormPageOrientation.PORTRAIT.value
    )
    migrated.setdefault("visible_axis_top", None)
    migrated.setdefault("visible_axis_bottom", None)
    migrated.setdefault("revision", 1)
    # Recenter legacy bottom titles on both form levels, not interval labels.
    if version <= 18 and isinstance(columns, list):
        for column in columns:
            if not isinstance(column, dict):
                continue
            if column.get("title_position") == "bottom":
                column["title_position"] = "center"
            tracks = column.get("tracks")
            if isinstance(tracks, list):
                for track in tracks:
                    if not isinstance(track, dict):
                        continue
                    if track.get("title_position") == "bottom":
                        track["title_position"] = "center"
                    if (
                        track.get("kind") == TrackKind.LBA.value
                        and track.get("lba_label_orientation") == "vertical_top_to_bottom"
                    ):
                        track["lba_label_orientation"] = "vertical_bottom_to_top"
    # Match the corrected tablet and print direction once for older forms.
    if version <= 19 and isinstance(columns, list):
        for column in columns:
            if not isinstance(column, dict):
                continue
            tracks = column.get("tracks")
            if not isinstance(tracks, list):
                continue
            for track in tracks:
                if (
                    isinstance(track, dict)
                    and track.get("kind") == TrackKind.CALCIMETRY.value
                    and track.get("calcimetry_label_orientation") == "vertical_top_to_bottom"
                ):
                    track["calcimetry_label_orientation"] = "vertical_bottom_to_top"
    migrated["schema_version"] = FORM_SCHEMA_VERSION
    return migrated


def _migrate_binding_to_linear_default(binding: dict[str, Any]) -> None:
    """Convert one legacy logarithmic form binding to a linear default."""

    if binding.get("x_scale") != XScale.LOGARITHMIC.value:
        binding.setdefault("x_scale", XScale.LINEAR.value)
        return
    binding["x_scale"] = XScale.LINEAR.value
    minimum = binding.get("x_min")
    maximum = binding.get("x_max")
    if (
        isinstance(minimum, (int, float))
        and not isinstance(minimum, bool)
        and isinstance(maximum, (int, float))
        and not isinstance(maximum, bool)
        and minimum > 0
        and maximum > 0
    ):
        binding["x_min"] = 0.0


def _string(
    data: dict[str, Any], key: str, *, allow_empty: bool = False, default: str | None = None
) -> str:
    value = data.get(key, default)
    if not isinstance(value, str) or (not allow_empty and not value.strip()):
        raise TypeError(f"{key} должен быть строкой")
    return value


def _string_mapping(data: dict[str, Any], key: str) -> dict[str, str]:
    value = data.get(key, {})
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ValueError(f"{key} должен быть объектом")
    return {
        str(item_key): str(item_value)
        for item_key, item_value in value.items()
        if isinstance(item_key, str) and isinstance(item_value, str)
    }


def _optional_string(data: dict[str, Any], key: str) -> str | None:
    value = data.get(key)
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise TypeError(f"{key} должен быть строкой или null")
    return value


def _boolean(data: dict[str, Any], key: str, *, default: bool) -> bool:
    value = data.get(key, default)
    if not isinstance(value, bool):
        raise TypeError(f"{key} должен быть логическим")
    return value


def _optional_boolean(data: dict[str, Any], key: str) -> bool | None:
    value = data.get(key)
    if value is not None and not isinstance(value, bool):
        raise TypeError(f"{key} должен быть логическим или null")
    return value


def _number(data: dict[str, Any], key: str, *, default: float | int) -> float | int:
    value = data.get(key, default)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError(f"{key} должен быть числом")
    return value


def _integer(data: dict[str, Any], key: str, *, default: int) -> int:
    value = data.get(key, default)
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{key} должен быть целым числом")
    return value


def _optional_number(data: dict[str, Any], key: str) -> float | None:
    value = data.get(key)
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError(f"{key} должен быть числом или null")
    return float(value)


def _list(data: dict[str, Any], key: str, *, default: list[Any] | None = None) -> list[Any]:
    value = data.get(key, default)
    if not isinstance(value, list):
        raise TypeError(f"{key} должен быть списком")
    return value