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
    ("max(,5;2,)", 2), ("round(2,75, 1)", 2.8),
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
