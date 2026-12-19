import pytest

from geoworkbench.ui.branding import (
    application_icon,
    about_program_logo_pixmap,
    home_background_pixmap,
    logo_pixmap,
)


def test_packaged_logo_loads_and_scales(qapp) -> None:
    original = logo_pixmap()
    scaled = logo_pixmap(128)

    assert not original.isNull()
    assert original.width() == 1254
    assert original.height() == 1254
    assert not scaled.isNull()
    assert scaled.width() <= 128
    assert scaled.height() <= 128
    about = about_program_logo_pixmap(420, 420)
    assert not about.isNull()
    assert about.width() <= 420
    assert about.height() <= 420
    background = home_background_pixmap(220, 640)
    assert not background.isNull()
    assert background.width() == 220
    assert background.height() == 640
    assert not application_icon().isNull()
    assert application_icon().pixmap(64, 64).width() == 64


def test_logo_rejects_invalid_target_size(qapp) -> None:
    with pytest.raises(ValueError, match="положительным"):
        logo_pixmap(0)


def test_branding_uses_one_canonical_logo_resource() -> None:
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    branding_source = (
        root / "src" / "geoworkbench" / "ui" / "branding.py"
    ).read_text(encoding="utf-8")
    canonical_logo = "stratovey-studio-logo.svg"
    legacy_about_logo = "about-program-" + "logo.png"
    legacy_geologist_logo = "geologist-" + "logo.png"

    assert f"resources/{canonical_logo}" in branding_source
    assert "resources/stratovey-studio-icon.svg" in branding_source
    assert (root / "src/geoworkbench/resources/stratovey-studio-print.png").is_file()
    assert 'resources/home-geology-background.svg' in branding_source
    assert legacy_about_logo not in branding_source
    assert legacy_geologist_logo not in branding_source
    assert (root / "src" / "geoworkbench" / "resources" / canonical_logo).is_file()
    assert (
        root / "src" / "geoworkbench" / "resources" / "home-geology-background.svg"
    ).is_file()
    assert not (
        root / "src" / "geoworkbench" / "resources" / legacy_about_logo
    ).exists()
    assert not (
        root / "src" / "geoworkbench" / "resources" / legacy_geologist_logo
    ).exists()

    candidates = [
        root / "README.md",
        *sorted((root / "src").rglob("*.py")),
        *sorted((root / "tests").rglob("*.py")),
        *sorted((root / "docs").rglob("*.md")),
    ]
    offenders = [
        str(candidate.relative_to(root))
        for candidate in candidates
        if candidate != Path(__file__).resolve()
        and (
            legacy_about_logo in candidate.read_text(encoding="utf-8")
            or legacy_geologist_logo in candidate.read_text(encoding="utf-8")
        )
    ]
    assert offenders == []


def test_emblem_sizes_and_wordmark_contrast(qapp) -> None:
    from importlib.resources import files

    from PySide6.QtGui import QColor, QImage

    from geoworkbench.ui.branding import emblem_pixmap

    assert {16, 32, 64, 256} <= {size.width() for size in application_icon().availableSizes()}
    assert emblem_pixmap(72).toImage().pixelColor(36, 10) == QColor("#102B42")
    assert about_program_logo_pixmap(420, 420).toImage().pixelColor(10, 310) == QColor("white")
    data = files("geoworkbench").joinpath("resources/stratovey-studio-print.png").read_bytes()
    header = QImage.fromData(data)
    assert (header.width(), header.height()) == (1200, 390)
    assert header.pixelColor(0, 0) == QColor("white")
    assert header.pixelColor(174, 70) == QColor("#102B42")
