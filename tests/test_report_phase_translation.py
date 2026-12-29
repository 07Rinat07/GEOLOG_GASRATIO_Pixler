"""The same preliminary fluid evidence must not become a proven result in translation."""
import pytest

from geoworkbench.services.hydrocarbon_interpretation import build_hydrocarbon_interpretation_report, hydrocarbon_interpretation_html
from geoworkbench.services.localization import AppLanguage
from test_hydrocarbon_interpretation import _session


@pytest.mark.parametrize(('language', 'method', 'caution'), (
    (AppLanguage.RU, 'По Пикслеру', 'Продуктивность требует подтверждения.'),
    (AppLanguage.KK, 'Пикслер әдісі бойынша', 'Өнімділігі растауды қажет етеді.'),
    (AppLanguage.EN, 'Pixler:', 'Productivity requires confirmation.'),
))
def test_gas_phase_report_remains_preliminary_in_each_language(language, method, caution):
    session = _session()
    dataset = session.current_dataset
    assert dataset is not None
    dataset.curves['C1'].values[40:43] = 300.0
    for mnemonic in ('C2', 'C3', 'IC4', 'NC4', 'IC5', 'NC5'):
        dataset.curves[mnemonic].values[40:43] = 0.1
    dataset.curves["C3"].values[40:43] = 1.0
    report = build_hydrocarbon_interpretation_report(session)
    assert report.candidates[0].interval_character is not None and report.candidates[0].interval_character < 0.5
    text = hydrocarbon_interpretation_html(report, language)
    assert method in text and caution in text
    if language is AppLanguage.KK:
        assert 'По Пикслеру' not in text
        assert 'өнімді газ фазасын растайды' not in text
    elif language is AppLanguage.EN:
        assert 'Ch supports a productive gas phase' not in text
