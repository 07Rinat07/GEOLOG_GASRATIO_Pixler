from __future__ import annotations

import pytest
from PySide6.QtWidgets import QApplication, QFrame, QLabel

from geoworkbench.ui.file_workspace_v3 import FileWorkspaceWidget


def _application() -> QApplication:
    application = QApplication.instance()
    if application is None:
        application = QApplication([])
    return application


def _label_texts(widget: FileWorkspaceWidget) -> list[str]:
    return [label.text() for label in widget.findChildren(QLabel)]


def test_help_cards_are_attached_to_the_correct_tabs() -> None:
    _application()
    widget = FileWorkspaceWidget(language="ru")
    expected = (
        "Как работать с документом",
        "Как работают PDF-инструменты",
        "Как создать логотип",
        "Как работать с архивами",
        "Как пользоваться расчётами",
    )
    for index, heading in enumerate(expected):
        page = widget.sections.widget(index)
        assert page is not None
        card = page.findChild(QFrame, "expertHelpCard")
        assert card is not None
        labels = card.findChildren(QLabel)
        assert labels and labels[0].text() == heading
    widget.deleteLater()


def test_kazakh_workspace_has_no_known_russian_visual_regressions() -> None:
    _application()
    widget = FileWorkspaceWidget(language="kk")
    texts = _label_texts(widget)
    forbidden = (
        "Пакетные операции с PDF",
        "Источники нового архива",
        "Результаты обновляются сразу",
        "Быстрый порядок работы",
        "Выделенная область",
        "Состояние",
    )
    assert not any(any(fragment in value for fragment in forbidden) for value in texts)
    assert any("PDF топтық операциялары" in value for value in texts)
    assert any("Жылдам жұмыс тәртібі" in value for value in texts)
    widget.deleteLater()


def test_english_workspace_has_no_known_russian_visual_regressions() -> None:
    _application()
    widget = FileWorkspaceWidget(language="en")
    texts = _label_texts(widget)
    forbidden = (
        "Пакетные операции с PDF",
        "Источники нового архива",
        "Результаты обновляются сразу",
        "Быстрый порядок работы",
        "Выделенная область",
        "Состояние",
    )
    assert not any(any(fragment in value for fragment in forbidden) for value in texts)
    assert any("Batch PDF operations" in value for value in texts)
    assert any("Quick workflow" in value for value in texts)
    widget.deleteLater()


@pytest.mark.parametrize(("language", "prefix", "pipe", "bottom"), [
    ("ru", "Ошибка исходных данных", "Диаметр трубы", "Подошва"),
    ("kk", "Бастапқы деректер қатесі", "Құбыр диаметрі", "Қабат табаны"),
    ("en", "Input error", "Pipe diameter", "Formation bottom"),
])
def test_drilling_validation_and_recovery(qapp, language, prefix, pipe, bottom):
    widget = FileWorkspaceWidget(language=language)
    try:
        for field in (widget.drill_flow, widget.mud_tvd):
            assert field.minimum() == pytest.approx(0.001)
            field.setValue(0)
            assert field.value() == pytest.approx(0.001)
        widget.drill_tvd.setValue(0)
        assert "0.000 MPa" in widget.drill_result.text()
        widget.drill_pipe_d.setValue(widget.drill_hole_d.value())
        assert widget.drill_result.text().startswith(f"{prefix}: {pipe}")
        widget.geo_top_tvd.setValue(widget.geo_bottom_tvd.value() + 1)
        assert widget.geo_result.text().startswith(f"{prefix}: {bottom}")
        for value in ("1e307", "1e200", "1/0"):
            widget.pipe_od_in.setText(value)
            message = widget.pipe_result.text()
            assert message.startswith(prefix)
            assert not any(token in message for token in ("inf", "nan", "Result too large", "calc_"))
        widget.pipe_od_in.setText("7 1/2")
        assert "190.500 mm" in widget.pipe_result.text()
    finally:
        widget.close()
        widget.deleteLater()
