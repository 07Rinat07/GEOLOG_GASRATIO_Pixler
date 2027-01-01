import pytest

from geoworkbench.files.engineering import EngineeringCalculator, EngineeringExpressionError, UnitConverter
from geoworkbench.files.petroleum_calculations import parse_inches
from geoworkbench.ui.file_workspace_widget import FileWorkspaceWidget


@pytest.mark.parametrize(("expression", "expected"), [
    ("2,75", 2.75), ("2.75", 2.75), ("1,2e3", 1200),
    (",5", 0.5), ("5,", 5), ("2 + ,5", 2.5), ("round(,5)", 0),
    ("round(2.9)", 3), ("round(2;9)", 2), ("round(2, 9)", 2),
    ("round(2.75, 1)", 2.8), ("round(2,75;1)", 2.8),
    ("max(2,9)", 9), ("pow(2,3)", 8), ("max(1,5;2,75)", 2.75),
    ("max(,5;2,0)", 2), ("round(2,75, 1)", 2.8),
    ("max(sin(0,5);round(2,75;1))", 2.8),
    ("10 - 1 / 2", 9.5), ("10 - 1/2", 9.5),
    ("-0 1/2", -0.5), ("-0½", -0.5),
    ("2 +1 1/2", 3.5), ("2 -1½", 0.5),
    ("2 1/2 + 1/4", 2.75), ("7½", 7.5), ("7 1/2", 7.5),
    ("sqrt(144)+sin(pi/2)", 13),
])
def test_expression_grammar_valid(expression: str, expected: float) -> None:
    assert EngineeringCalculator().evaluate(expression) == pytest.approx(expected)


@pytest.mark.parametrize("expression", [
    "round(2,9)", "max(1,5,2,75)", "round(2.75;1.5)",
    "True", "False", "True+2", "1/0", "1e309", "pow(1;1001)", "pow(1,1001)",
    "round(2,75,1)", "max(1, 2,3)", "1;2", "__import__(1)", "[1,2]",
    "10-1/2", "2+7-1/2",
    "max(1;2;3;4;5;6;7;8;9;10;11;12;13;14;15;16;17)",
])
def test_expression_grammar_rejects_ambiguous_or_unsafe(expression: str) -> None:
    with pytest.raises(EngineeringExpressionError):
        EngineeringCalculator().evaluate(expression)


@pytest.mark.parametrize("value", [True, False, "True", "False"])
def test_converter_rejects_boolean(value: str | bool) -> None:
    with pytest.raises(EngineeringExpressionError):
        UnitConverter().convert(value, "length", "in", "mm")


@pytest.mark.parametrize("value", ["7-1/2", "7 1/2", "7½"])
def test_oilfield_inch_fraction_is_preserved(value: str) -> None:
    assert parse_inches(value) == pytest.approx(7.5)
    assert UnitConverter().convert(value, "length", "in", "mm") == pytest.approx(190.5)


@pytest.mark.parametrize(("language", "token"), [
    ("ru", "Неоднознач"), ("kk", "Екіұшты"), ("en", "Ambiguous"),
])
def test_live_grammar_and_button_conversion_agree(qapp, language: str, token: str) -> None:
    widget = FileWorkspaceWidget(language=language)
    try:
        widget.converter_category.setCurrentIndex(widget.converter_category.findData("length"))
        widget.converter_source.setCurrentIndex(widget.converter_source.findData("in"))
        widget.converter_target.setCurrentIndex(widget.converter_target.findData("mm"))
        widget.converter_value.setText("7-1/2")
        widget._convert_units_live()
        assert float(widget.converter_result.text()) == pytest.approx(190.5)
        assert ";" in widget.expression_input.toolTip()
        assert "7-1/2" in widget.converter_value.toolTip()
        widget._convert_units()
        assert float(widget.converter_result.text()) == pytest.approx(190.5)
        widget.expression_input.setText("10 - 1 / 2")
        widget._calculate_expression_live()
        assert float(widget.expression_result.text()) == pytest.approx(9.5)
        widget.expression_input.setText("10-1/2")
        widget._calculate_expression_live()
        assert not widget.expression_result.text()
        assert "7 1/2" in widget._calculator_error.text()
        assert "7 - 1/2" in widget._calculator_error.text()
        widget.expression_input.setText("round(2,9)")
        widget._calculate_expression_live()
        assert not widget.expression_result.text()
        assert token.lower() in widget._calculator_error.text().lower()
        widget.converter_value.setText("round(2,9)")
        widget._convert_units_live()
        assert not widget.converter_result.text()
        assert not widget._converter_equation.text()
        assert token.lower() in widget._converter_error.text().lower()
        widget.expression_input.setText("round(2.75;1.5)")
        widget._calculate_expression_live()
        assert not widget.expression_result.text()
        assert widget._calculator_error.text() == {
            "ru": "Точность округления должна быть целым числом.",
            "kk": "Дөңгелектеу дәлдігі бүтін сан болуы керек.",
            "en": "Rounding precision must be an integer.",
        }[language]
        widget.expression_input.setText("round(2;9)")
        widget.converter_value.setText("7½")
        widget._calculate_expression_live()
        widget._convert_units_live()
        assert widget.expression_result.text() == "2"
        assert float(widget.converter_result.text()) == pytest.approx(190.5)
        assert not widget._calculator_error.text()
        assert not widget._converter_error.text()
    finally:
        widget.deleteLater()


@pytest.mark.parametrize(("expression", "expected"), [
    ("1/2-1/4", 0.25), ("1 / 2-1/4", 0.25), ("-1/2-1/4", -0.75),
    ("1 1/2-1/4", 1.25), ("1½-1/4", 1.25), ("1e-3-1/2", -0.499),
    ("1,2e−3-1/2", -0.4988), ("1−,5", 0.5), ("−,5", -0.5),
    ("1,2-1/2", 0.7), ("1.2-1/2", 0.7), ("1,2e+3-1/2", 1199.5),
    ("1,2e-3-1/2", -0.4988), ("1−1/2", 0.5), ("−0½", -0.5),
    ("max(1/2-1/4; 0,1)", 0.25), ("-1½**2", -2.25),
])
def test_fraction_subtraction_uses_complete_operands(expression, expected):
    assert EngineeringCalculator().evaluate(expression) == pytest.approx(expected)


@pytest.mark.parametrize("value", ['1"e2', '1″e2', '7"1/2', '7″1/2', '7"2', '7″2', '7""', '7″"', '"7',
                                   '7 1/2″″', '7″-1/2', '7" 1/2'])
def test_inch_mark_cannot_join_or_split_digits(value):
    with pytest.raises(ValueError):
        parse_inches(value)
    with pytest.raises(ValueError):
        UnitConverter().convert(value, "length", "in", "mm")


@pytest.mark.parametrize("value", ['7-1/2"', '7 1/2″', '7½″', '7.5"', '7,5″'])
def test_single_trailing_inch_mark(value):
    assert parse_inches(value) == pytest.approx(7.5)
    assert UnitConverter().convert(value, "length", "in", "mm") == pytest.approx(190.5)
    with pytest.raises(ValueError):
        UnitConverter().convert(value, "length", "m", "mm")


def test_mathematical_minus_is_not_an_inch_hyphen():
    assert parse_inches("7−1/2") == pytest.approx(6.5)
    assert parse_inches("7-1/2") == pytest.approx(7.5)


@pytest.mark.parametrize(("language", "zero", "invalid"), [
    ("ru", "Деление на ноль невозможно.", "Проверьте выражение"),
    ("kk", "Нөлге бөлуге болмайды.", "Өрнекті"),
    ("en", "Cannot divide by zero.", "Check the expression"),
])
def test_live_and_explicit_errors_recover_in_both_fields(qapp, monkeypatch, language, zero, invalid):
    from PySide6.QtWidgets import QMessageBox

    warnings = []
    monkeypatch.setattr(QMessageBox, "warning", lambda parent, title, text: warnings.append(text))
    widget = FileWorkspaceWidget(language=language)
    try:
        widget.converter_category.setCurrentIndex(widget.converter_category.findData("length"))
        widget.converter_source.setCurrentIndex(widget.converter_source.findData("in"))
        widget.converter_target.setCurrentIndex(widget.converter_target.findData("mm"))
        for expression, expected in [
            ("1/0", zero), ("7 1/0", zero), ("sqrt(-1)", invalid),
            ("1,2,3", invalid), ("1,5.2", invalid), ("1;2", invalid),
        ]:
            widget.expression_input.setText("1/2-1/4")
            widget.converter_value.setText("7-1/2")
            qapp.processEvents()
            assert widget.expression_result.text() == "0.25"
            assert widget.converter_result.text() == "190.5"
            assert widget._converter_equation.text()
            assert not widget._calculator_error.text() and not widget._converter_error.text()
            widget.expression_input.setText(expression)
            widget.converter_value.setText(expression)
            qapp.processEvents()
            assert widget._calculator_error.text().startswith(expected)
            assert widget._converter_error.text() == widget._calculator_error.text()
            assert not widget.expression_result.text() and not widget.converter_result.text()
            assert not widget._converter_equation.text()
            warnings.clear()
            widget._calculate_expression()
            widget._convert_units()
            assert warnings == [widget._calculator_error.text()] * 2
        widget.converter_value.setText("7-1/2")
        widget.converter_source.setCurrentIndex(widget.converter_source.findData("m"))
        qapp.processEvents()
        assert not widget.converter_result.text() and not widget._converter_equation.text()
        assert "7 - 1/2" in widget._converter_error.text()
        widget.converter_source.setCurrentIndex(widget.converter_source.findData("in"))
        qapp.processEvents()
        assert widget.converter_result.text() == "190.5"
        widget.pipe_od_in.setText('7″1/2')
        assert " mm" not in widget.pipe_result.text()
        widget.pipe_od_in.setText('7-1/2"')
        assert "190.500 mm" in widget.pipe_result.text()
    finally:
        widget.close()
        widget.deleteLater()


@pytest.mark.parametrize("expression", [
    "max(10, -2; 3)", "max(10,-2;3)", "max(10, +2; 3)", "max(10,−2;3)",
    "round(2,9,)", "round(2,9;)", "pow(2;3;)", "pow(2,3, )", "min(1, 2,)",
    "round(2;9,)", "max(1;2,)", "max(,5;2,)", "max(10,; 3)", "round(2,75;1,)",
    "round(max(1;2;);1)", "max(1;;2)", "round(2,75; 1; )",
])
def test_mixed_delimiters_and_empty_arguments_are_not_evaluated(expression):
    with pytest.raises(EngineeringExpressionError):
        EngineeringCalculator().evaluate(expression)


@pytest.mark.parametrize(("expression", "expected"), [
    ("max(10, -2, 3)", 10), ("max(10; -2; 3)", 10), ("max(10 -2; 3)", 8),
    ("round(2,9;0)", 3), ("pow(2;3)", 8), ("max(10, -2)", 10),
    ("max(1,2;3,4)", 3.4), ("1, -2", -1),
])
def test_complete_argument_lists_preserve_decimal_and_operator_semantics(expression, expected):
    assert EngineeringCalculator().evaluate(expression) == pytest.approx(expected)


@pytest.mark.parametrize("language", ["ru", "kk", "en"])
def test_converter_buttons_reparse_compact_fraction_after_swapping(qapp, monkeypatch, language):
    from PySide6.QtWidgets import QMessageBox

    warnings = []
    monkeypatch.setattr(QMessageBox, "warning", lambda parent, title, text: warnings.append(text))
    widget = FileWorkspaceWidget(language=language)
    try:
        layout = widget.converter_category.parentWidget().layout()
        convert = layout.itemAtPosition(1, 4).widget()
        swap = layout.itemAtPosition(2, 0).widget()
        widget.converter_category.setCurrentIndex(widget.converter_category.findData("length"))
        widget.converter_source.setCurrentIndex(widget.converter_source.findData("in"))
        widget.converter_target.setCurrentIndex(widget.converter_target.findData("mm"))
        widget.converter_value.setText("7-1/2")
        qapp.processEvents()
        assert widget.converter_result.text() == "190.5"
        convert.click()
        assert widget.converter_result.text() == "190.5" and not warnings
        swap.click()
        qapp.processEvents()
        assert widget.converter_source.currentData() == "mm"
        assert widget.converter_target.currentData() == "in"
        assert not widget.converter_result.text() and not widget._converter_equation.text()
        assert not warnings
        convert.click()
        assert warnings == [widget._converter_error.text()]
        assert "7 - 1/2" in warnings[0]
        assert not widget.converter_result.text() and not widget._converter_equation.text()
        swap.click()
        qapp.processEvents()
        assert widget.converter_source.currentData() == "in"
        assert widget.converter_target.currentData() == "mm"
        assert widget.converter_value.text() == "7-1/2"
        assert widget.converter_result.text() == "190.5"
        assert widget._converter_equation.text() and not widget._converter_error.text()
        convert.click()
        assert widget.converter_result.text() == "190.5" and len(warnings) == 1
    finally:
        widget.close()
        widget.deleteLater()
