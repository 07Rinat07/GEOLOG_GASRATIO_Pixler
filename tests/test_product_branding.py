from __future__ import annotations

from pathlib import Path

from geoworkbench.brand import (
    APPLICATION_DISPLAY_NAME,
    APPLICATION_PRODUCT_LINE,
    APPLICATION_SUITE_NAME,
    DIAGNOSTIC_BUNDLE_PREFIX,
    QT_STORAGE_APPLICATION_NAME,
    REPORT_BRAND_WORDMARK,
)


LEGACY_DISPLAY_NAMES = (
    "GeoLog Package (",
    "GeoLog Project (",
    "GeoLog-backup-",
    "GeoLog-restored",
    "GeoWorkbench project",
    "~Other GeoWorkbench ",
    "библиотеки GEOLOG ",
    "GEOLOG built-in industry aliases",
    "GEOLOG Sensors and mnemonic reference",
    "GEOLOG GASRATIO@Pixler",
    "GASRATIO@Pixler",
    "Geolog GASRATIO&Pixler",
    "GEOLOG GASRATIO&PIXLER",
)


def test_canonical_product_name_is_shared_by_application_and_reports() -> None:
    assert APPLICATION_DISPLAY_NAME == "STRATOVEY STUDIO"
    assert QT_STORAGE_APPLICATION_NAME == "DIGITAL GEOLOG GASRATIO&PIXLER"
    assert REPORT_BRAND_WORDMARK == APPLICATION_DISPLAY_NAME
    assert f"{APPLICATION_PRODUCT_LINE} {APPLICATION_SUITE_NAME}" == APPLICATION_DISPLAY_NAME
    assert DIAGNOSTIC_BUNDLE_PREFIX == "STRATOVEY_STUDIO_diagnostics"


def test_legacy_display_names_are_not_present_in_product_text_sources() -> None:
    root = Path(__file__).resolve().parents[1]
    candidates = [
        root / "README.md",
        root / "LICENSE",
        root / "src/geoworkbench/resources/sensors.ru.json",
        *sorted((root / "src").rglob("*.py")),
        *sorted((root / "tests").rglob("*.py")),
        *sorted((root / "docs").rglob("*.md")),
        *sorted((root / "src/geoworkbench/resources/i18n").glob("*.json")),
    ]
    offenders: list[str] = []
    for path in candidates:
        if path == Path(__file__).resolve():
            continue
        text = path.read_text(encoding="utf-8")
        searchable_text = text.replace(APPLICATION_DISPLAY_NAME, "<CANONICAL_PRODUCT_NAME>")
        if path == root / "src/geoworkbench/brand.py":
            searchable_text = searchable_text.replace(
                f'QT_STORAGE_APPLICATION_NAME = "{QT_STORAGE_APPLICATION_NAME}"', ""
            )
        for legacy_name in LEGACY_DISPLAY_NAMES:
            if legacy_name in searchable_text:
                offenders.append(f"{path.relative_to(root)}: {legacy_name}")
    assert offenders == []


def test_canonical_report_wordmark_literal_has_one_source_of_truth() -> None:
    root = Path(__file__).resolve().parents[1]
    canonical = "STRATOVEY STUDIO"
    allowed = root / "src" / "geoworkbench" / "brand.py"
    offenders: list[str] = []
    for path in sorted((root / "src").rglob("*.py")):
        if path == allowed:
            continue
        if canonical in path.read_text(encoding="utf-8"):
            offenders.append(str(path.relative_to(root)))
    assert offenders == []


def test_qt_display_name_does_not_replace_the_storage_identifier() -> None:
    root = Path(__file__).resolve().parents[1]
    main = (root / "src/geoworkbench/app/main.py").read_text(encoding="utf-8")
    assert "app.setApplicationName(QT_STORAGE_APPLICATION_NAME)" in main
    assert "app.setApplicationDisplayName(APPLICATION_DISPLAY_NAME)" in main


def test_new_brand_is_present_in_all_localized_startup_and_help_texts() -> None:
    import json

    root = Path(__file__).resolve().parents[1]
    for language in ("ru", "kk", "en"):
        path = root / f"src/geoworkbench/resources/i18n/{language}.json"
        labels = json.loads(path.read_text(encoding="utf-8"))
        for key in ("startup.version", "home.open_project_description", "ui.help.open_project"):
            assert APPLICATION_DISPLAY_NAME in labels[key]
