"""Confirm only those form metadata edits that would remove existing print links."""
from __future__ import annotations

from collections.abc import Iterable
from copy import deepcopy

from PySide6.QtWidgets import QMessageBox, QWidget

from geoworkbench.forms.models import FormDocument
from geoworkbench.forms.print_variants import retain_compatible_headers
from geoworkbench.printing.header_catalog import HeaderCatalogItem
from geoworkbench.services.localization import AppLanguage


def confirm_compatible_header_links(
    parent: QWidget,
    form: FormDocument,
    choices: Iterable[HeaderCatalogItem],
    *,
    language: AppLanguage,
    title: str,
) -> bool:
    """Check both paired links and the fallback; leave the draft intact on No."""
    candidate = deepcopy(form)
    retain_compatible_headers(candidate, choices)
    if (
        candidate.print_header_template_id == form.print_header_template_id
        and candidate.print_header_template_ids == form.print_header_template_ids
    ):
        return True

    message = {
        AppLanguage.RU: (
            "При изменении языка или семейства формы будут сняты несовместимые связи "
            "с печатными шапками. Сами шапки останутся в каталоге. "
            "Сохранить форму с оставшимися совместимыми связями?"
        ),
        AppLanguage.KK: (
            "Пішіннің тілі немесе тобы өзгергенде баспа тақырыптарымен үйлесімсіз "
            "байланыстар алынып тасталады. Тақырыптардың өздері каталогта қалады. "
            "Пішінді қалған үйлесімді байланыстармен сақтау керек пе?"
        ),
        AppLanguage.EN: (
            "Changing the form language or family will remove incompatible print-header links. "
            "The headers themselves will remain in the catalog. "
            "Save the form with the remaining compatible links?"
        ),
    }[language]
    decision = QMessageBox.question(
        parent, title, message,
        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        QMessageBox.StandardButton.No,
    )
    if decision != QMessageBox.StandardButton.Yes:
        return False
    form.print_header_template_id = candidate.print_header_template_id
    form.print_header_template_ids = candidate.print_header_template_ids
    return True
