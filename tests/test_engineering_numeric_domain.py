import pytest

from geoworkbench.files.engineering import EngineeringCalculator, EngineeringExpressionError, EngineeringNumericDomainError, UnitConverter
from geoworkbench.ui.file_workspace_widget import FileWorkspaceWidget


@pytest.mark.parametrize("expression", [
    "(-1)**0.5", "9" * 400, "1e309", "1/(1e309)", "1/(1e308*10)",
    "exp(1000)", "(-8)**(1/3)",
])
def test_engineering_rejects_out_of_real_numeric_domain(expression: str) -> None:
    with pytest.raises(EngineeringExpressionError):
        EngineeringCalculator().evaluate(expression)


@pytest.mark.parametrize("value", [float("inf"), float("nan"), 10**400, 1e308])
def test_converter_rejects_nonfinite_numeric_input_or_result(value: float) -> None:
    with pytest.raises(ValueError):
        UnitConverter().convert(value, "length", "km", "mm")


@pytest.mark.parametrize(
    ("language", "message"),
    [
        ("ru", "Допустимы только конечные действительные числа."),
        ("kk", "Тек ақырлы нақты сандарға рұқсат етіледі."),
        ("en", "Only finite real numbers are supported."),
    ],
)
@pytest.mark.parametrize("invalid", ["(-1)**0.5", "9" * 400, "1/(1e309)"])
def test_numeric_domain_ui_clears_stale_outputs_and_recovers(
    qapp, language: str, message: str, invalid: str,
) -> None:
    widget = FileWorkspaceWidget(language=language)
    try:
        widget.expression_input.setText("3")
        widget.converter_value.setText("2")
        qapp.processEvents()
        assert widget.expression_result.text() == "3"
        assert widget.converter_result.text()
        widget.expression_input.blockSignals(True)
        widget.expression_input.setText(invalid)
        widget.expression_input.blockSignals(False)
        widget.converter_value.blockSignals(True)
        widget.converter_value.setText(invalid)
        widget.converter_value.blockSignals(False)
        widget._calculate_expression_live()
        widget._convert_units_live()
        assert not widget.expression_result.text()
        assert not widget.converter_result.text()
        assert not widget._converter_equation.text()
        assert widget._calculator_error.text() == message
        assert widget._converter_error.text() == message
        assert widget._localized_error(EngineeringNumericDomainError()) == message

        widget.expression_input.setText("sqrt(144)")
        widget.converter_value.setText("1")
        qapp.processEvents()
        assert widget.expression_result.text() == "12"
        assert widget.converter_result.text()
        assert not widget._calculator_error.text()
        assert not widget._converter_error.text()
    finally:
        widget.deleteLater()
