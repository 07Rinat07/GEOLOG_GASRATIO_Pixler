from __future__ import annotations

from html import escape
from pathlib import Path

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)

from geoworkbench.importers.skf_importer import import_skf_file
from geoworkbench.project.header_catalog_draft import HeaderCatalogDraft
from geoworkbench.project.masterlog_template_controller import MasterlogTemplateController
from geoworkbench.printing.header_catalog import (
    HeaderCatalogItem,
    resolve_catalog_header,
)
from geoworkbench.services.localization import AppLanguage
from geoworkbench.ui.header_preview_widget import (
    HeaderPreviewDialog,
    HeaderPreviewWidget,
)
from geoworkbench.ui.window_geometry import fit_window_to_screen


_CATALOG_TEXT = {
    "both": {
        AppLanguage.RU: 'Книжная и альбомная',
        AppLanguage.KK: 'Кітаптық және альбомдық',
        AppLanguage.EN: 'Portrait and landscape',
    },
    "portrait": {
        AppLanguage.RU: 'Книжная',
        AppLanguage.KK: 'Кітаптық',
        AppLanguage.EN: 'Portrait',
    },
    "landscape": {
        AppLanguage.RU: 'Альбомная',
        AppLanguage.KK: 'Альбомдық',
        AppLanguage.EN: 'Landscape',
    },
    "add": {
        AppLanguage.RU: 'Добавить...',
        AppLanguage.KK: 'Қосу...',
        AppLanguage.EN: 'Add...',
    },
    "import_button": {
        AppLanguage.RU: 'Импорт шапки из SKF...',
        AppLanguage.KK: 'SKF тақырыбын импорттау...',
        AppLanguage.EN: 'Import SKF header...',
    },
    "edit": {
        AppLanguage.RU: 'Редактировать...',
        AppLanguage.KK: 'Өңдеу...',
        AppLanguage.EN: 'Edit...',
    },
    "duplicate": {
        AppLanguage.RU: 'Дублировать...',
        AppLanguage.KK: 'Көшірмелеу...',
        AppLanguage.EN: 'Duplicate...',
    },
    "rename": {
        AppLanguage.RU: 'Переименовать...',
        AppLanguage.KK: 'Атын өзгерту...',
        AppLanguage.EN: 'Rename...',
    },
    "delete": {
        AppLanguage.RU: 'Удалить',
        AppLanguage.KK: 'Жою',
        AppLanguage.EN: 'Delete',
    },
    "preview": {
        AppLanguage.RU: 'Развернуть предпросмотр...',
        AppLanguage.KK: 'Алдын ала қарауды кеңейту...',
        AppLanguage.EN: 'Expand preview...',
    },
    "use": {
        AppLanguage.RU: 'Использовать шапку',
        AppLanguage.KK: 'Тақырыпты қолдану',
        AppLanguage.EN: 'Use header',
    },
    "close": {
        AppLanguage.RU: 'Закрыть',
        AppLanguage.KK: 'Жабу',
        AppLanguage.EN: 'Close',
    },
    "orientation": {
        AppLanguage.RU: 'Ориентация',
        AppLanguage.KK: 'Бағыт',
        AppLanguage.EN: 'Orientation',
    },
    "preferred": {
        AppLanguage.RU: 'Рекомендуемая ориентация',
        AppLanguage.KK: 'Ұсынылатын бағыт',
        AppLanguage.EN: 'Preferred orientation',
    },
    "factory_tag": {
        AppLanguage.RU: 'заводская',
        AppLanguage.KK: 'зауыттық',
        AppLanguage.EN: 'factory',
    },
    "factory_read_only": {
        AppLanguage.RU: 'заводская, только чтение',
        AppLanguage.KK: 'зауыттық, тек оқу',
        AppLanguage.EN: 'factory, read-only',
    },
    "user": {
        AppLanguage.RU: 'пользовательская',
        AppLanguage.KK: 'пайдаланушының',
        AppLanguage.EN: 'user-created',
    },
    "elements": {
        AppLanguage.RU: 'Элементов',
        AppLanguage.KK: 'Элементтер',
        AppLanguage.EN: 'Elements',
    },
    "height": {
        AppLanguage.RU: 'Высота',
        AppLanguage.KK: 'Биіктік',
        AppLanguage.EN: 'Height',
    },
    "kind": {
        AppLanguage.RU: 'Тип',
        AppLanguage.KK: 'Түрі',
        AppLanguage.EN: 'Type',
    },
    "mm": {
        AppLanguage.RU: 'мм',
        AppLanguage.KK: 'мм',
        AppLanguage.EN: 'mm',
    },
    "name": {
        AppLanguage.RU: 'Название',
        AppLanguage.KK: 'Атауы',
        AppLanguage.EN: 'Name',
    },
    "new_title": {
        AppLanguage.RU: 'Новая печатная шапка',
        AppLanguage.KK: 'Жаңа баспа тақырыбы',
        AppLanguage.EN: 'New print header',
    },
    "new_default": {
        AppLanguage.RU: 'Новая шапка',
        AppLanguage.KK: 'Жаңа тақырып',
        AppLanguage.EN: 'New header',
    },
    "import_title": {
        AppLanguage.RU: 'Импорт печатной шапки',
        AppLanguage.KK: 'Баспа тақырыбын импорттау',
        AppLanguage.EN: 'Import print header',
    },
    "all_files": {
        AppLanguage.RU: 'Все файлы',
        AppLanguage.KK: 'Барлық файлдар',
        AppLanguage.EN: 'All files',
    },
    "warnings": {
        AppLanguage.RU: 'Предупреждения',
        AppLanguage.KK: 'Ескертулер',
        AppLanguage.EN: 'Warnings',
    },
    "imported": {
        AppLanguage.RU: 'Шапка импортирована: {name}',
        AppLanguage.KK: 'Тақырып импортталды: {name}',
        AppLanguage.EN: 'Header imported: {name}',
    },
    "images": {
        AppLanguage.RU: 'Изображений',
        AppLanguage.KK: 'Суреттер',
        AppLanguage.EN: 'Images',
    },
    "copy_factory": {
        AppLanguage.RU: 'Копировать заводскую шапку',
        AppLanguage.KK: 'Зауыттық тақырыпты көшіру',
        AppLanguage.EN: 'Copy factory header',
    },
    "duplicate_title": {
        AppLanguage.RU: 'Дублировать печатную шапку',
        AppLanguage.KK: 'Баспа тақырыбын көшірмелеу',
        AppLanguage.EN: 'Duplicate print header',
    },
    "copy_suffix": {
        AppLanguage.RU: ' — копия',
        AppLanguage.KK: ' — көшірме',
        AppLanguage.EN: ' — copy',
    },
    "rename_title": {
        AppLanguage.RU: 'Переименовать печатную шапку',
        AppLanguage.KK: 'Баспа тақырыбының атын өзгерту',
        AppLanguage.EN: 'Rename print header',
    },
    "remove_question": {
        AppLanguage.RU: 'Удалить печатную шапку «{name}» из каталога?',
        AppLanguage.KK: '«{name}» баспа тақырыбын каталогтан жою керек пе?',
        AppLanguage.EN: 'Delete print header ‘{name}’ from the catalog?',
    },
}


class HeaderCatalogDialog(QDialog):
    """Independent catalog of factory and user-editable print headers."""

    def __init__(
        self,
        controller: MasterlogTemplateController,
        parent=None,
        *,
        language: AppLanguage = AppLanguage.RU,
        selection_mode: bool = False,
        target_template_id: str | None = None,
        family_choices: tuple[tuple[str, str], ...] = (),
        include_linked: bool = True,
    ) -> None:
        super().__init__(parent)
        self.controller = controller
        self.language = language
        self.selection_mode = selection_mode
        self.target_template_id = target_template_id
        self.family_choices = family_choices
        self.include_linked = include_linked
        self.selected_catalog_id: str | None = None
        self._refreshing = False
        self.setWindowTitle(
            {
                AppLanguage.RU: "Каталог печатных шапок",
                AppLanguage.KK: "Баспа тақырыптарының каталогы",
                AppLanguage.EN: "Print header catalog",
            }[language]
        )
        self.list = QListWidget()
        self.list.setObjectName("header-catalog-list")
        self.list.currentItemChanged.connect(lambda *_: self._refresh_details())
        self.list.itemDoubleClicked.connect(lambda _item: self._use_or_edit())
        self.preview = HeaderPreviewWidget(controller.session, self, language=language)
        self.preview.setObjectName("header-catalog-visual-preview")
        self.preview.setMinimumSize(620, 390)
        self.details = QLabel()
        self.details.setWordWrap(True)
        self.orientation = QComboBox()
        self.orientation.addItem(self._t("both"), "both")
        self.orientation.addItem(self._t("portrait"), "portrait")
        self.orientation.addItem(self._t("landscape"), "landscape")
        self.orientation.currentIndexChanged.connect(self._orientation_changed)
        self.header_language_combo = QComboBox()
        self.header_language_combo.setObjectName("header-catalog-language")
        self.header_language_combo.addItem({
            AppLanguage.RU: "Не указан", AppLanguage.KK: "Көрсетілмеген", AppLanguage.EN: "Unspecified",
        }[language], None)
        self.header_language_combo.addItem({
            AppLanguage.RU: "Все языки", AppLanguage.KK: "Барлық тілдер", AppLanguage.EN: "All languages",
        }[language], "all")
        for label, code in (("Русский", "ru"), ("Қазақша", "kk"), ("English", "en")):
            self.header_language_combo.addItem(label, code)
        self.header_language_combo.currentIndexChanged.connect(self._variant_changed)
        self.header_family_combo = QComboBox()
        self.header_family_combo.setObjectName("header-catalog-family")
        self.header_family_combo.currentIndexChanged.connect(self._variant_changed)

        add_button = QPushButton(self._t("add"))
        add_button.clicked.connect(self._add)
        import_button = QPushButton(self._t("import_button"))
        import_button.clicked.connect(self._import_skf)
        self.edit_button = QPushButton(self._t("edit"))
        self.edit_button.clicked.connect(self._edit)
        self.duplicate_button = QPushButton(self._t("duplicate"))
        self.duplicate_button.clicked.connect(self._duplicate)
        self.rename_button = QPushButton(self._t("rename"))
        self.rename_button.clicked.connect(self._rename)
        self.delete_button = QPushButton(self._t("delete"))
        self.delete_button.clicked.connect(self._delete)
        self.preview_button = QPushButton(self._t("preview"))
        self.preview_button.clicked.connect(self._open_preview)
        self.use_button = QPushButton(self._t("use"))
        self.use_button.clicked.connect(self._use)
        close_button = QPushButton(self._t("close"))
        close_button.clicked.connect(self.reject)

        buttons = QHBoxLayout()
        for button in (
            add_button,
            import_button,
            self.edit_button,
            self.duplicate_button,
            self.rename_button,
            self.delete_button,
        ):
            buttons.addWidget(button)

        right = QVBoxLayout()
        right.addWidget(self.preview, 1)
        right.addWidget(self.details)
        form = QFormLayout()
        form.addRow(self._t("preferred"), self.orientation)
        form.addRow({
            AppLanguage.RU: "Язык шапки", AppLanguage.KK: "Тақырып тілі", AppLanguage.EN: "Header language",
        }[language], self.header_language_combo)
        form.addRow({
            AppLanguage.RU: "Семейство формы", AppLanguage.KK: "Пішіндер тобы", AppLanguage.EN: "Form family",
        }[language], self.header_family_combo)
        right.addLayout(form)
        right.addWidget(self.preview_button)
        if selection_mode:
            right.addWidget(self.use_button)
        right.addWidget(close_button)

        left = QVBoxLayout()
        left.addWidget(self.list, 1)
        left.addLayout(buttons)

        root = QHBoxLayout(self)
        root.addLayout(left, 1)
        root.addLayout(right, 2)
        fit_window_to_screen(
            self,
            preferred=QSize(1500, 900),
            minimum=QSize(760, 500),
        )
        self.refresh()

    def _t(self, key: str, **values: object) -> str:
        return _CATALOG_TEXT[key][self.language].format(**values)

    def refresh(self, selected_id: str | None = None) -> None:
        selected_id = selected_id or self._selected_id()
        self._refreshing = True
        self.list.clear()
        for item in self._available_items():
            label = item.name + (f"  [{self._t('factory_tag')}]" if item.read_only else "")
            row = QListWidgetItem(label)
            row.setData(Qt.ItemDataRole.UserRole, item.catalog_id)
            self.list.addItem(row)
            if item.catalog_id == selected_id:
                self.list.setCurrentItem(row)
        if self.list.currentItem() is None and self.list.count():
            self.list.setCurrentRow(0)
        self._refresh_details()
        self._refreshing = False

    def _selected_id(self) -> str | None:
        row = self.list.currentItem()
        if row is None:
            return None
        value = row.data(Qt.ItemDataRole.UserRole)
        return str(value) if isinstance(value, str) else None

    def _available_items(self) -> tuple[HeaderCatalogItem, ...]:
        return tuple(
            item for item in self.controller.header_catalog_items(
                self.language, include_language_variants=self.include_linked,
            )
            if self.include_linked or not item.form_family_id
        )

    def _selected_item(self) -> HeaderCatalogItem | None:
        selected = self._selected_id()
        if selected is None:
            return None
        return next(
            (
                item
                for item in self._available_items()
                if item.catalog_id == selected
            ),
            None,
        )

    def _refresh_details(self) -> None:
        item = self._selected_item()
        if item is None:
            self.details.clear()
            self.preview.set_template(None)
            self.preview_button.setEnabled(False)
            return
        try:
            template = resolve_catalog_header(
                self.controller.session.project.masterlog_templates, item.catalog_id
            )
        except KeyError:
            template = None
        self.preview.set_template(template)
        self.preview_button.setEnabled(template is not None)
        orientation_names = {key: self._t(key) for key in ("both", "portrait", "landscape")}
        self.details.setText(
            f"<b>{escape(item.name)}</b><br>"
            f"{self._t('elements')}: {item.element_count}<br>"
            f"{self._t('height')}: {item.header_height_mm:g} {self._t('mm')}<br>"
            f"{self._t('kind')}: {self._t('factory_read_only' if item.read_only else 'user')}<br>"
            f"{self._t('orientation')}: {escape(orientation_names.get(item.preferred_orientation, item.preferred_orientation))}"
            + (f"<br><br>{escape(item.description)}" if item.description else "")
        )
        index = self.orientation.findData(item.preferred_orientation)
        self.orientation.blockSignals(True)
        self.orientation.setCurrentIndex(max(0, index))
        self.orientation.blockSignals(False)
        self.orientation.setEnabled(not item.read_only)
        self.header_language_combo.blockSignals(True)
        self.header_family_combo.blockSignals(True)
        try:
            preferred = "all" if item.preferred_language == "both" else item.preferred_language
            self.header_language_combo.setCurrentIndex(max(
                0, self.header_language_combo.findData(preferred),
            ))
            self.header_family_combo.clear()
            self.header_family_combo.addItem({
                AppLanguage.RU: "Не связано", AppLanguage.KK: "Байланыстырылмаған", AppLanguage.EN: "Not linked",
            }[self.language], None)
            from geoworkbench.forms.print_variants import factory_print_variants

            families: dict[str, str] = {}
            for variant in factory_print_variants():
                if variant.language is self.language:
                    families.setdefault(variant.family_id, variant.form.name)
            families.update(dict(self.family_choices))
            if item.form_family_id:
                families.setdefault(item.form_family_id, item.form_family_id)
            for family_id, title in sorted(families.items(), key=lambda pair: pair[1].casefold()):
                self.header_family_combo.addItem(title, family_id)
            self.header_family_combo.setCurrentIndex(max(
                0, self.header_family_combo.findData(item.form_family_id),
            ))
        finally:
            self.header_language_combo.blockSignals(False)
            self.header_family_combo.blockSignals(False)
        self.header_language_combo.setEnabled(not item.read_only)
        self.header_family_combo.setEnabled(not item.read_only)
        editable = not item.read_only
        self.rename_button.setEnabled(editable)
        self.delete_button.setEnabled(editable)
        self.edit_button.setEnabled(True)
        self.duplicate_button.setEnabled(True)

    def _orientation_changed(self) -> None:
        if self._refreshing:
            return
        item = self._selected_item()
        if item is None or item.read_only:
            return
        template = self.controller.session.project.masterlog_templates.get(item.catalog_id)
        if template is None:
            return
        self.controller.set_header_preferred_orientation(
            item.catalog_id, str(self.orientation.currentData() or "both"),
        )
        self._refresh_details()

    def _variant_changed(self) -> None:
        if self._refreshing:
            return
        item = self._selected_item()
        if item is None or item.read_only:
            return
        self.controller.set_header_variant_metadata(
            item.catalog_id, language=self.header_language_combo.currentData(),
            family_id=self.header_family_combo.currentData(),
        )
        self._refresh_details()

    def _ask_name(self, title: str, value: str) -> str | None:
        name, accepted = QInputDialog.getText(self, title, self._t("name"), text=value)
        return name.strip() if accepted else None

    def _add(self) -> None:
        name = self._ask_name(self._t("new_title"), self._t("new_default"))
        if name is None:
            return
        draft = HeaderCatalogDraft(self.controller.session)
        try:
            template = draft.controller.create_header_template(
                name,
                preferred_orientation=str(self.orientation.currentData() or "both"),
            )
        except ValueError as exc:
            QMessageBox.warning(self, self.windowTitle(), str(exc))
            return
        draft.controller.set_header_variant_metadata(
            template.template_id, language=self.header_language_combo.currentData(),
            family_id=self.header_family_combo.currentData(),
        )
        self._open_editor(template.template_id, draft)

    def _import_skf(self) -> None:
        filename, _ = QFileDialog.getOpenFileName(
            self,
            self._t("import_title"),
            "",
            f"Delphi SKF (*.skf);;{self._t('all_files')} (*)",
        )
        if not filename:
            return
        source = Path(filename)
        try:
            result = import_skf_file(source)
        except (OSError, RuntimeError, ValueError) as exc:
            QMessageBox.warning(self, self.windowTitle(), str(exc))
            return
        name = self._ask_name(self._t("import_title"), result.header_template.name)
        if name is None:
            return
        try:
            template = self.controller.import_header_template(
                result.header_template, result.image_assets, name
            )
        except ValueError as exc:
            QMessageBox.warning(self, self.windowTitle(), str(exc))
            return
        self.refresh(template.template_id)
        warning = ""
        if result.report.warnings:
            warning = f"\n\n{self._t('warnings')}:\n- " + "\n- ".join(result.report.warnings)
        QMessageBox.information(
            self,
            self.windowTitle(),
            f"{self._t('imported', name=template.name)}\n"
            f"{self._t('elements')}: {len(template.header_elements)}\n"
            f"{self._t('images')}: {len(result.image_assets)}{warning}",
        )

    def _open_preview(self) -> None:
        item = self._selected_item()
        if item is None:
            return
        try:
            template = resolve_catalog_header(
                self.controller.session.project.masterlog_templates, item.catalog_id
            )
        except KeyError as exc:
            QMessageBox.warning(self, self.windowTitle(), str(exc))
            return
        HeaderPreviewDialog(
            template,
            self.controller.session,
            self,
            language=self.language,
            edit_callback=self._edit,
        ).exec()

    def _edit(self) -> None:
        item = self._selected_item()
        if item is None:
            return
        draft = HeaderCatalogDraft(self.controller.session)
        catalog_id = item.catalog_id
        if item.read_only:
            name = self._ask_name(self._t("copy_factory"), item.name)
            if name is None:
                return
            try:
                template = draft.controller.copy_header_catalog_item(catalog_id, name)
            except ValueError as exc:
                QMessageBox.warning(self, self.windowTitle(), str(exc))
                return
            catalog_id = template.template_id
        self._open_editor(catalog_id, draft)

    def _open_editor(self, template_id: str, draft: HeaderCatalogDraft | None = None) -> None:
        from geoworkbench.ui.masterlog_header_dialog import MasterlogHeaderDialog

        draft = draft or HeaderCatalogDraft(self.controller.session)
        editor = MasterlogHeaderDialog(
            draft.controller, template_id, self, language=self.language, catalog_draft=True,
        )
        try:
            if editor.exec() == QDialog.DialogCode.Accepted:
                selected = editor.saved_catalog_id or template_id
                draft.commit(selected)
                self.refresh(selected)
        finally:
            editor.deleteLater()

    def _duplicate(self) -> None:
        item = self._selected_item()
        if item is None:
            return
        name = self._ask_name(self._t("duplicate_title"), item.name + self._t("copy_suffix"))
        if name is None:
            return
        try:
            template = self.controller.copy_header_catalog_item(item.catalog_id, name)
        except (KeyError, ValueError) as exc:
            QMessageBox.warning(self, self.windowTitle(), str(exc))
            return
        self.refresh(template.template_id)

    def _rename(self) -> None:
        item = self._selected_item()
        if item is None or item.read_only:
            return
        name = self._ask_name(self._t("rename_title"), item.name)
        if name is None:
            return
        try:
            self.controller.rename(item.catalog_id, name)
        except (KeyError, ValueError) as exc:
            QMessageBox.warning(self, self.windowTitle(), str(exc))
            return
        self.refresh(item.catalog_id)

    def _delete(self) -> None:
        item = self._selected_item()
        if item is None or item.read_only:
            return
        answer = QMessageBox.question(
            self,
            self.windowTitle(),
            self._t("remove_question", name=item.name),
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            self.controller.delete(item.catalog_id)
        except (KeyError, ValueError) as exc:
            QMessageBox.warning(self, self.windowTitle(), str(exc))
            return
        self.refresh()

    def _use_or_edit(self) -> None:
        if self.selection_mode:
            self._use()
        else:
            self._edit()

    def _use(self) -> None:
        item = self._selected_item()
        if item is None:
            return
        if self.target_template_id is not None:
            try:
                self.controller.apply_header_catalog_item(
                    self.target_template_id, item.catalog_id
                )
            except (KeyError, ValueError) as exc:
                QMessageBox.warning(self, self.windowTitle(), str(exc))
                return
        self.selected_catalog_id = item.catalog_id
        self.accept()
