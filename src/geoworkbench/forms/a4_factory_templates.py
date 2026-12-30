from __future__ import annotations

from copy import deepcopy
from typing import Literal

from geoworkbench.forms.complex_gas import complex_gas_form
from geoworkbench.forms.models import (
    FormAxisKind,
    FormDocument,
    FormPageOrientation,
    ParameterBinding,
)
from geoworkbench.forms.templates import (
    _axis_column,
    _binding,
    _curve_column,
    _factory,
    _gas_component_bindings,
    _special_column,
    _with_a4_print_headers,
)
from geoworkbench.tablet.models import CurveStyle, TrackKind, XScale

TemplateLanguage = Literal["ru", "kk", "en"]

A4_FACTORY_TEMPLATE_IDS: tuple[str, ...] = (
    "factory-masterlog-a4-portrait",
    "factory-masterlog-a4-landscape",
    "factory-technology-a4-portrait",
    "factory-technology-a4-landscape",
    "factory-daily-a4-portrait",
    "factory-daily-a4-landscape",
    "factory-complex-gas-a4-portrait",
    "factory-complex-gas-a4-landscape",
    "factory-composite-log-a4-portrait",
    "factory-composite-log-a4-landscape",
)

_TEXT = {
    "portrait": {"ru": "A4 книжная", "kk": "A4 кітаптық", "en": "A4 portrait"},
    "landscape": {"ru": "A4 альбомная", "kk": "A4 альбомдық", "en": "A4 landscape"},
    "masterlog": {"ru": "MASTERLOG", "kk": "MASTERLOG", "en": "MASTERLOG"},
    "technology": {
        "ru": "Технология",
        "kk": "Бұрғылау технологиясы",
        "en": "Drilling technology",
    },
    "daily": {
        "ru": "Суточная технологическая форма",
        "kk": "Тәуліктік технологиялық пішін",
        "en": "Daily drilling form",
    },
    "complex_gas": {
        "ru": "Интегрированный газовый каротаж C1–C5",
        "kk": "C1–C5 интеграцияланған газ каротажы",
        "en": "Integrated C1–C5 gas log",
    },
    "composite_log": {
        "ru": "Композитный каротаж",
        "kk": "Композиттік каротаж",
        "en": "Composite Log",
    },
    "stratigraphy": {"ru": "Стратиграфия", "kk": "Стратиграфия", "en": "Stratigraphy"},
    "lithology": {"ru": "Литология", "kk": "Литология", "en": "Lithology"},
    "cuttings": {"ru": "Шламограмма", "kk": "Шламограмма", "en": "Cuttings log"},
    "rock_description": {
        "ru": "Описание пород",
        "kk": "Тау жыныстарының сипаттамасы",
        "en": "Rock description",
    },
    "calcimetry": {"ru": "Кальциметрия", "kk": "Кальциметрия", "en": "Calcimetry"},
    "calcite_short": {"ru": "Cal", "kk": "Cal", "en": "Cal"},
    "dolomite_short": {"ru": "Dol", "kk": "Dol", "en": "Dol"},
    "insoluble_short": {"ru": "IR", "kk": "IR", "en": "IR"},
    "lba": {"ru": "ЛБА", "kk": "ЛБА", "en": "LBA"},
    "drilling": {"ru": "Бурение", "kk": "Бұрғылау", "en": "Drilling"},
    "gas": {
        "ru": "Абсолютные газы C1–C5",
        "kk": "C1–C5 абсолюттік газдары",
        "en": "Absolute gas C1–C5",
    },
    "normalized": {"ru": "Нормализованный газ", "kk": "Нормаланған газ", "en": "Normalized gas"},
    "relative": {
        "ru": "Относительные коэффициенты",
        "kk": "Салыстырмалы коэффициенттер",
        "en": "Relative gas ratios",
    },
    "pixler": {"ru": "Коэффициенты Pixler", "kk": "Pixler коэффициенттері", "en": "Pixler ratios"},
    "interpretation": {"ru": "Интерпретация", "kk": "Интерпретация", "en": "Interpretation"},
    "mechanics": {"ru": "Механика бурения", "kk": "Бұрғылау механикасы", "en": "Drilling mechanics"},
    "hydraulics": {
        "ru": "Гидравлика и раствор",
        "kk": "Гидравлика және ерітінді",
        "en": "Hydraulics and mud",
    },
    "pumps": {"ru": "Насосы и расходы", "kk": "Сорғылар және шығындар", "en": "Pumps and flow"},
    "pits": {"ru": "Объёмы ёмкостей", "kk": "Ыдыстар көлемі", "en": "Pit volumes"},
    "daily_ops": {"ru": "Суточные операции", "kk": "Тәуліктік операциялар", "en": "Daily operations"},
    "mud_gas": {"ru": "Раствор и газ", "kk": "Ерітінді және газ", "en": "Mud and gas"},
    "comments": {
        "ru": "События и комментарии",
        "kk": "Оқиғалар мен түсініктемелер",
        "en": "Events and comments",
    },
    "total_gas": {"ru": "Суммарный газ", "kk": "Жалпы газ", "en": "Total gas"},
    "torque": {"ru": "Крутящий момент", "kk": "Айналу моменті", "en": "Torque"},
    "hook_load": {"ru": "Вес на крюке", "kk": "Ілмектегі салмақ", "en": "Hook load"},
    "flow_in": {"ru": "Расход на входе", "kk": "Кірістегі шығын", "en": "Flow in"},
    "flow_out": {"ru": "Расход на выходе", "kk": "Шығыстағы шығын", "en": "Flow out"},
    "mud_density_in": {
        "ru": "Плотность раствора на входе",
        "kk": "Кірістегі ерітінді тығыздығы",
        "en": "Mud density in",
    },
    "pump_1_spm": {"ru": "Насос 1 SPM", "kk": "1-сорғы SPM", "en": "Pump 1 SPM"},
    "pump_2_spm": {"ru": "Насос 2 SPM", "kk": "2-сорғы SPM", "en": "Pump 2 SPM"},
    "total_pit_volume": {
        "ru": "Общий объём ёмкостей",
        "kk": "Ыдыстардың жалпы көлемі",
        "en": "Total pit volume",
    },
    "pit_1": {"ru": "Ёмкость 1", "kk": "1-ыдыс", "en": "Pit 1"},
    "pit_2": {"ru": "Ёмкость 2", "kk": "2-ыдыс", "en": "Pit 2"},
    "pit_3": {"ru": "Ёмкость 3", "kk": "3-ыдыс", "en": "Pit 3"},
    "hole_depth": {
        "ru": "Глубина скважины",
        "kk": "Ұңғыма тереңдігі",
        "en": "Hole depth",
    },
    "bit_depth": {"ru": "Глубина долота", "kk": "Қашау тереңдігі", "en": "Bit depth"},
    "mud_temperature_in": {
        "ru": "Температура раствора на входе",
        "kk": "Кірістегі ерітінді температурасы",
        "en": "Mud temperature in",
    },
    "mud_temperature_out": {
        "ru": "Температура раствора на выходе",
        "kk": "Шығыстағы ерітінді температурасы",
        "en": "Mud temperature out",
    },
    "correlation": {
        "ru": "Корреляция и ствол",
        "kk": "Корреляция және ұңғыма оқпаны",
        "en": "Correlation and borehole",
    },
    "resistivity": {
        "ru": "Удельное сопротивление",
        "kk": "Меншікті кедергі",
        "en": "Resistivity",
    },
    "density_neutron": {
        "ru": "Плотностной–нейтронный",
        "kk": "Тығыздық–нейтрондық",
        "en": "Density–neutron",
    },
    "sonic": {
        "ru": "Акустический каротаж",
        "kk": "Акустикалық каротаж",
        "en": "Sonic log",
    },
    "gamma_ray": {"ru": "Гамма-каротаж", "kk": "Гамма-каротаж", "en": "Gamma ray"},
    "sp": {"ru": "Потенциал ПС", "kk": "Өздік потенциал", "en": "Spontaneous potential"},
    "caliper": {"ru": "Кавернометрия", "kk": "Кавернометрия", "en": "Caliper"},
    "bit_size": {"ru": "Диаметр долота", "kk": "Қашау диаметрі", "en": "Bit diameter"},
    "deep_resistivity": {"ru": "Глубокое УЭС", "kk": "Терең кедергі", "en": "Deep resistivity"},
    "medium_resistivity": {"ru": "Среднее УЭС", "kk": "Орта кедергі", "en": "Medium resistivity"},
    "shallow_resistivity": {"ru": "Микро УЭС", "kk": "Микро кедергі", "en": "Shallow resistivity"},
    "bulk_density": {"ru": "Объёмная плотность", "kk": "Көлемдік тығыздық", "en": "Bulk density"},
    "neutron_porosity": {"ru": "Нейтронная пористость", "kk": "Нейтрондық кеуектілік", "en": "Neutron porosity"},
    "photoelectric": {"ru": "Фотоэлектрический фактор", "kk": "Фотоэлектрлік фактор", "en": "Photoelectric factor"},
    "density_correction": {"ru": "Поправка плотности", "kk": "Тығыздық түзетуі", "en": "Density correction"},
    "sonic_interval_time": {"ru": "Интервальное время", "kk": "Интервалдық уақыт", "en": "Interval transit time"},
}


def _language(language: str) -> TemplateLanguage:
    return language if language in {"ru", "kk", "en"} else "ru"  # type: ignore[return-value]


def _t(key: str, language: TemplateLanguage) -> str:
    return _TEXT[key][language]


def factory_label_translations() -> tuple[dict[str, str], ...]:
    """Return A4 captions that can appear in persisted factory layouts."""

    return tuple(_TEXT.values())


def _name(base: str, language: TemplateLanguage, orientation: str) -> str:
    return f"{_t(base, language)} — {_t(orientation, language)}"


def _finalize(form: FormDocument, profile: str, orientation: str) -> FormDocument:
    _with_a4_print_headers(form, profile)
    suffix = f"-{orientation}"
    form.family_id = (
        form.form_id[: -len(suffix)] if form.form_id.endswith(suffix) else form.form_id
    )
    form.preferred_page_orientation = FormPageOrientation(orientation)
    form.print_header_template_id = form.print_header_template_ids[orientation]
    form.validate()
    return form


def _instance_binding(
    binding_id: str,
    canonical_id: str,
    display_name: str,
    unit: str,
    color: str,
) -> ParameterBinding:
    return ParameterBinding(
        binding_id=binding_id,
        canonical_parameter_id=canonical_id,
        display_name=display_name,
        unit=unit,
        style=CurveStyle(color=color),
        x_scale=XScale.LINEAR,
    )


def _absolute_gas(language: TemplateLanguage) -> list[ParameterBinding]:
    return [
        _binding("TOTAL_GAS", _t("total_gas", language), "%", "#dc2626", width=2.0),
        *_gas_component_bindings(language),
    ]


def _normalized_gas() -> list[ParameterBinding]:
    return [
        _binding("TG_NORM", "TG NORM", "norm", "#7c3aed", width=2.0),
        _binding("C1_NORM", "C1 NORM", "norm", "#2563eb"),
        _binding("C2_NORM", "C2 NORM", "norm", "#16a34a"),
        _binding("C3_NORM", "C3 NORM", "norm", "#9333ea"),
        _binding("IC4_NORM", "iC4 NORM", "norm", "#ea580c"),
        _binding("NC4_NORM", "nC4 NORM", "norm", "#ca8a04"),
        _binding("IC5_NORM", "iC5 NORM", "norm", "#0891b2"),
        _binding("NC5_NORM", "nC5 NORM", "norm", "#475569"),
    ]


def _axis(axis: FormAxisKind, language: TemplateLanguage, width: int):
    return _axis_column(axis, language, width=width)


def _masterlog(language: TemplateLanguage, orientation: str) -> FormDocument:
    landscape = orientation == "landscape"
    columns = [
        _axis(FormAxisKind.DEPTH, language, 55 if landscape else 64),
        _special_column(
            f"column-a4-{orientation}-stratigraphy",
            _t("stratigraphy", language),
            TrackKind.STRATIGRAPHY,
            55 if landscape else 48,
        ),
        _special_column(
            f"column-a4-{orientation}-lithology",
            _t("lithology", language),
            TrackKind.LITHOLOGY,
            70 if landscape else 48,
        ),
        _special_column(
            f"column-a4-{orientation}-cuttings",
            _t("cuttings", language),
            TrackKind.CUTTINGS,
            80 if landscape else 48,
        ),
        _special_column(
            f"column-a4-{orientation}-calcimetry",
            _t("calcimetry", language),
            TrackKind.CALCIMETRY,
            60 if landscape else 48,
            [
                _binding(
                    "CACO3",
                    _t("calcite_short", language),
                    "%",
                    "#06b6d4",
                    x_min=0,
                    x_max=100,
                ),
                _binding(
                    "CAMG_CO3_2",
                    _t("dolomite_short", language),
                    "%",
                    "#8b5cf6",
                    x_min=0,
                    x_max=100,
                ),
                _binding(
                    "INSOLUBLE_RESIDUE",
                    _t("insoluble_short", language),
                    "%",
                    "#94a3b8",
                    x_min=0,
                    x_max=100,
                ),
            ],
        ),
        _special_column(
            f"column-a4-{orientation}-lba",
            _t("lba", language),
            TrackKind.LBA,
            60 if landscape else 48,
        ),
        _curve_column(
            f"column-a4-{orientation}-drilling",
            _t("drilling", language),
            [
                _binding("ROP", "ROP", "m/h", "#dc2626"),
                _binding("WOB", "WOB", "t", "#2563eb"),
                _binding("RPM", "RPM", "rpm", "#16a34a"),
                _binding("SPP", "SPP", "atm", "#9333ea"),
            ],
            240 if landscape else 144,
        ),
        _curve_column(
            f"column-a4-{orientation}-gas",
            _t("gas", language),
            _absolute_gas(language),
            260 if landscape else 144,
        ),
    ]
    columns.append(
        _special_column(
            f"column-a4-{orientation}-interpretation",
            _t("rock_description", language),
            TrackKind.INTERPRETATION,
            140 if landscape else 106,
        )
    )
    return _finalize(
        _factory(
            f"factory-masterlog-a4-{orientation}",
            _name("masterlog", language, orientation),
            FormAxisKind.DEPTH,
            columns,
            language,
        ),
        "masterlog",
        orientation,
    )


def _technology(language: TemplateLanguage, orientation: str) -> FormDocument:
    landscape = orientation == "landscape"
    columns = [
        _axis(FormAxisKind.DEPTH, language, 55 if landscape else 48),
        _curve_column(
            f"column-tech-{orientation}-mechanics",
            _t("mechanics", language),
            [
                _binding("ROP", "ROP", "m/h", "#dc2626"),
                _binding("WOB", "WOB", "t", "#2563eb"),
                _binding("RPM", "RPM", "rpm", "#16a34a"),
                _binding("TQ", _t("torque", language), "kN·m", "#9333ea"),
                _binding("HKLD", _t("hook_load", language), "t", "#475569"),
            ],
            260 if landscape else 220,
        ),
        _curve_column(
            f"column-tech-{orientation}-hydraulics",
            _t("hydraulics", language),
            [
                _binding("SPP", "SPP", "atm", "#dc2626"),
                _binding("FLOW_IN", _t("flow_in", language), "L/s", "#0891b2"),
                _binding("FLOW_OUT", _t("flow_out", language), "L/s", "#0f766e"),
                _binding("MW_IN", _t("mud_density_in", language), "g/cm³", "#7c3aed"),
            ],
            250 if landscape else 220,
        ),
        _curve_column(
            f"column-tech-{orientation}-pumps",
            _t("pumps", language),
            [
                _binding("SPM1", _t("pump_1_spm", language), "min-1", "#2563eb"),
                _binding("SPM2", _t("pump_2_spm", language), "min-1", "#9333ea"),
                _instance_binding(
                    f"binding-tech-{orientation}-pump-flow-in",
                    "FLOW_IN",
                    _t("flow_in", language),
                    "L/s",
                    "#0891b2",
                ),
                _instance_binding(
                    f"binding-tech-{orientation}-pump-flow-out",
                    "FLOW_OUT",
                    _t("flow_out", language),
                    "L/s",
                    "#0f766e",
                ),
            ],
            240 if landscape else 220,
        ),
    ]
    if landscape:
        columns.append(
            _curve_column(
                "column-tech-landscape-pits",
                _t("pits", language),
                [
                    _binding("PIT_VOL", _t("total_pit_volume", language), "m³", "#111827"),
                    _binding("PIT1", _t("pit_1", language), "m³", "#fb923c"),
                    _binding("PIT2", _t("pit_2", language), "m³", "#facc15"),
                    _binding("PIT3", _t("pit_3", language), "m³", "#84cc16"),
                ],
                220,
            )
        )
    return _finalize(
        _factory(
            f"factory-technology-a4-{orientation}",
            _name("technology", language, orientation),
            FormAxisKind.DEPTH,
            columns,
            language,
        ),
        "technology",
        orientation,
    )


def _daily(language: TemplateLanguage, orientation: str) -> FormDocument:
    landscape = orientation == "landscape"
    columns = [
        _axis(FormAxisKind.TIME, language, 55 if landscape else 48),
        _curve_column(
            f"column-daily-{orientation}-ops",
            _t("daily_ops", language),
            [
                _binding("HOLE_DEPTH", _t("hole_depth", language), "m", "#2563eb"),
                _binding("BIT_DEPTH", _t("bit_depth", language), "m", "#111827"),
                _binding("ROP", "ROP", "m/h", "#dc2626"),
                _binding("HKLD", _t("hook_load", language), "t", "#0f766e"),
                _binding("RPM", "RPM", "rpm", "#16a34a"),
            ],
            250 if landscape else 220,
        ),
        _curve_column(
            f"column-daily-{orientation}-mud-gas",
            _t("mud_gas", language),
            [
                _binding("TEMP_IN", _t("mud_temperature_in", language), "°C", "#16a34a"),
                _binding("TEMP_OUT", _t("mud_temperature_out", language), "°C", "#d946ef"),
                _binding("MW_IN", _t("mud_density_in", language), "g/cm³", "#2563eb"),
                _binding("TOTAL_GAS", _t("total_gas", language), "%", "#dc2626"),
                _binding("C1", "C1", "%", "#0891b2"),
            ],
            250 if landscape else 220,
        ),
        _curve_column(
            f"column-daily-{orientation}-pits",
            _t("pits", language),
            [
                _binding("PIT_VOL", _t("total_pit_volume", language), "m³", "#111827"),
                _binding("PIT1", _t("pit_1", language), "m³", "#fb923c"),
                _binding("PIT2", _t("pit_2", language), "m³", "#facc15"),
                _binding("PIT3", _t("pit_3", language), "m³", "#84cc16"),
            ],
            240 if landscape else 220,
        ),
    ]
    if landscape:
        columns.append(
            _special_column(
                "column-daily-landscape-comments",
                _t("comments", language),
                TrackKind.TEXT,
                230,
            )
        )
    return _finalize(
        _factory(
            f"factory-daily-a4-{orientation}",
            _name("daily", language, orientation),
            FormAxisKind.TIME,
            columns,
            language,
        ),
        "operational_control",
        orientation,
    )


def _complex_gas(language: TemplateLanguage, orientation: str) -> FormDocument:
    """Build a complete seven-graph gas form that fits its named A4 orientation."""

    landscape = orientation == "landscape"
    form = complex_gas_form(language)
    form.form_id = f"factory-complex-gas-a4-{orientation}"
    form.name = _name("complex_gas", language, orientation)

    depth_width = 55 if landscape else 48
    graph_widths = (
        (100, 160, 110, 160, 150, 140, 130)
        if landscape
        else (80, 110, 80, 110, 100, 90, 86)
    )
    depth_index = 0
    graph_index = 0
    for column in form.columns:
        if column.tracks and column.tracks[0].kind is TrackKind.DEPTH:
            column.width = depth_width
            column.visible = depth_index == 0
            depth_index += 1
        else:
            column.width = graph_widths[graph_index]
            graph_index += 1

    if depth_index != 7 or graph_index != len(graph_widths):
        raise RuntimeError("Unexpected complex-gas column structure")
    return _finalize(form, "gas_interpretation", orientation)


def _composite_log(
    language: TemplateLanguage, orientation: str
) -> FormDocument:
    """Build an editable conventional open-hole composite well-log layout."""

    landscape = orientation == "landscape"
    widths = (
        (55, 168, 190, 210, 145, 70, 55, 140)
        if landscape
        else (48, 110, 128, 142, 100, 48, 48, 80)
    )
    columns = [
        _axis(FormAxisKind.DEPTH, language, widths[0]),
        _curve_column(
            f"column-composite-{orientation}-correlation",
            _t("correlation", language),
            [
                _binding("GR", _t("gamma_ray", language), "gAPI", "#16a34a", x_min=0, x_max=200),
                _binding("SP", _t("sp", language), "mV", "#2563eb", x_min=-100, x_max=100),
                _binding("CALI", _t("caliper", language), "in", "#dc2626", x_min=6, x_max=16),
                _binding("BS", _t("bit_size", language), "in", "#111827", x_min=6, x_max=16),
            ],
            widths[1],
        ),
        _curve_column(
            f"column-composite-{orientation}-resistivity",
            _t("resistivity", language),
            [
                _binding("ILD", _t("deep_resistivity", language), "ohm·m", "#dc2626", x_min=0.2, x_max=2000, x_scale=XScale.LOGARITHMIC),
                _binding("ILM", _t("medium_resistivity", language), "ohm·m", "#2563eb", x_min=0.2, x_max=2000, x_scale=XScale.LOGARITHMIC),
                _binding("MSFL", _t("shallow_resistivity", language), "ohm·m", "#16a34a", x_min=0.2, x_max=2000, x_scale=XScale.LOGARITHMIC),
            ],
            widths[2],
        ),
        _curve_column(
            f"column-composite-{orientation}-porosity",
            _t("density_neutron", language),
            [
                _binding("RHOB", _t("bulk_density", language), "g/cm³", "#dc2626", x_min=1.95, x_max=2.95),
                _binding("NPHI", _t("neutron_porosity", language), "%", "#2563eb", x_min=-15, x_max=45),
                _binding("PEF", _t("photoelectric", language), "b/e", "#9333ea", x_min=0, x_max=10),
                _binding("DRHO", _t("density_correction", language), "g/cm³", "#64748b", x_min=-0.25, x_max=0.25),
            ],
            widths[3],
        ),
        _curve_column(
            f"column-composite-{orientation}-sonic",
            _t("sonic", language),
            [
                _binding("DT", _t("sonic_interval_time", language), "µs/ft", "#0f766e", x_min=40, x_max=140),
            ],
            widths[4],
        ),
        _special_column(
            f"column-composite-{orientation}-lithology",
            _t("lithology", language),
            TrackKind.LITHOLOGY,
            widths[5],
        ),
        _special_column(
            f"column-composite-{orientation}-stratigraphy",
            _t("stratigraphy", language),
            TrackKind.STRATIGRAPHY,
            widths[6],
        ),
        _special_column(
            f"column-composite-{orientation}-description",
            _t("rock_description", language),
            TrackKind.TEXT,
            widths[7],
        ),
    ]
    return _finalize(
        _factory(
            f"factory-composite-log-a4-{orientation}",
            _name("composite_log", language, orientation),
            FormAxisKind.DEPTH,
            columns,
            language,
        ),
        "masterlog",
        orientation,
    )


def a4_factory_templates(language: str = "ru") -> dict[str, FormDocument]:
    lang = _language(language)
    forms = {
        "factory-masterlog-a4-portrait": _masterlog(lang, "portrait"),
        "factory-masterlog-a4-landscape": _masterlog(lang, "landscape"),
        "factory-technology-a4-portrait": _technology(lang, "portrait"),
        "factory-technology-a4-landscape": _technology(lang, "landscape"),
        "factory-daily-a4-portrait": _daily(lang, "portrait"),
        "factory-daily-a4-landscape": _daily(lang, "landscape"),
        "factory-complex-gas-a4-portrait": _complex_gas(lang, "portrait"),
        "factory-complex-gas-a4-landscape": _complex_gas(lang, "landscape"),
        "factory-composite-log-a4-portrait": _composite_log(lang, "portrait"),
        "factory-composite-log-a4-landscape": _composite_log(lang, "landscape"),
    }
    for form in forms.values():
        form.authored_language = lang
        form.validate()
    return {form_id: deepcopy(forms[form_id]) for form_id in A4_FACTORY_TEMPLATE_IDS}
