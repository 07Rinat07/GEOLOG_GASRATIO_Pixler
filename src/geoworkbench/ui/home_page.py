from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QEvent, QObject, QSize, QTimer, Qt
from PySide6.QtGui import QAction, QPalette
from PySide6.QtWidgets import (
    QFrame,
    QGraphicsOpacityEffect,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from geoworkbench.services.localization import AppLanguage, Localizer
from geoworkbench.brand import APPLICATION_DISPLAY_NAME
from geoworkbench.ui.branding import home_background_pixmap, emblem_pixmap
from geoworkbench.ui.drilling_animation import DrillingAnimation


@dataclass(frozen=True, slots=True)
class HomeAction:
    action: QAction
    description_key: str
    object_name: str
    primary: bool = False


class _ActionCard(QFrame):
    def __init__(self, spec: HomeAction, localizer: Localizer, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.spec = spec
        self.setObjectName("homeActionCard")
        self.setProperty("primary", spec.primary)
        self.setMinimumHeight(132)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 15)
        layout.setSpacing(8)

        self.button = QToolButton(self)
        self.button.setObjectName(spec.object_name)
        self.button.setDefaultAction(spec.action)
        self.button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.button.setIconSize(QSize(26, 26))
        self.button.setAutoRaise(False)
        self.button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        layout.addWidget(self.button)

        self.description = QLabel(self)
        self.description.setObjectName("homeActionDescription")
        self.description.setWordWrap(True)
        self.description.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        layout.addWidget(self.description, 1)
        self.retranslate(localizer)

    def retranslate(self, localizer: Localizer) -> None:
        self.description.setText(localizer.text(self.spec.description_key))


class HomePage(QWidget):
    """A clear, scrollable starting point for the desktop workflow."""

    def __init__(
        self,
        actions: tuple[HomeAction, ...],
        workspace_action: QAction,
        *,
        language: AppLanguage,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("homePage")
        self.language = language
        self.localizer = Localizer.create(language)
        self._dataset_name: str | None = None
        self._cards: list[_ActionCard] = []

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.scroll_area = QScrollArea(self)
        self.scroll_area.setObjectName("homeScrollArea")
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll_area.viewport().installEventFilter(self)
        outer.addWidget(self.scroll_area)

        self.background_art = QLabel(self.scroll_area.viewport())
        self.background_art.setObjectName("homeBackgroundArtwork")
        self.background_art.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.background_art.setAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )
        self.background_art.lower()
        background_opacity = QGraphicsOpacityEffect(self.background_art)
        background_opacity.setOpacity(0.18)
        self.background_art.setGraphicsEffect(background_opacity)
        self.background_art.hide()
        self._background_artwork_viewport_width = 0
        self._background_artwork_render_size: tuple[int, int] | None = None
        self._background_artwork_timer = QTimer(self)
        self._background_artwork_timer.setSingleShot(True)
        self._background_artwork_timer.setInterval(80)
        self._background_artwork_timer.timeout.connect(
            self._apply_background_artwork_layout
        )

        self.content = QWidget(self.scroll_area)
        self.content.setObjectName("homeContent")
        content_layout = QVBoxLayout(self.content)
        content_layout.setContentsMargins(34, 28, 34, 34)
        content_layout.setSpacing(22)
        self.scroll_area.setWidget(self.content)
        self.scroll_area.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
        content = self.content

        header = QHBoxLayout()
        header.setSpacing(18)
        logo = QLabel(content)
        logo.setPixmap(emblem_pixmap(72))
        logo.setFixedSize(76, 76)
        logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        header.addWidget(logo, 0, Qt.AlignmentFlag.AlignTop)
        heading = QVBoxLayout()
        heading.setSpacing(4)
        self.eyebrow = QLabel(content)
        self.eyebrow.setObjectName("homeEyebrow")
        self.title = QLabel(content)
        self.title.setObjectName("homeTitle")
        self.subtitle = QLabel(content)
        self.subtitle.setObjectName("homeSubtitle")
        self.subtitle.setWordWrap(True)
        heading.addWidget(self.eyebrow)
        heading.addWidget(self.title)
        heading.addWidget(self.subtitle)
        header.addLayout(heading, 1)
        dark_surface = self.palette().color(QPalette.ColorRole.Window).lightness() < 128
        self.drilling_animation = DrillingAnimation(dark=dark_surface, parent=content)
        self.drilling_animation.setObjectName("homeDrillingAnimation")
        self.drilling_animation.setFixedSize(250, 124)
        header.addWidget(self.drilling_animation, 0, Qt.AlignmentFlag.AlignRight)
        content_layout.addLayout(header)

        workspace = QFrame(content)
        workspace.setObjectName("homeWorkspaceCard")
        workspace_layout = QHBoxLayout(workspace)
        workspace_layout.setContentsMargins(18, 14, 14, 14)
        workspace_layout.setSpacing(16)
        workspace_text = QVBoxLayout()
        workspace_text.setSpacing(3)
        self.workspace_caption = QLabel(workspace)
        self.workspace_caption.setObjectName("homeWorkspaceCaption")
        self.workspace_value = QLabel(workspace)
        self.workspace_value.setObjectName("homeWorkspaceValue")
        self.workspace_value.setWordWrap(True)
        workspace_text.addWidget(self.workspace_caption)
        workspace_text.addWidget(self.workspace_value)
        workspace_layout.addLayout(workspace_text, 1)
        self.workspace_button = QToolButton(workspace)
        self.workspace_button.setObjectName("homeWorkspaceButton")
        self.workspace_button.setDefaultAction(workspace_action)
        self.workspace_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.workspace_button.setIconSize(QSize(22, 22))
        self.workspace_button.setAutoRaise(False)
        self.workspace_button.setCursor(Qt.CursorShape.PointingHandCursor)
        workspace_layout.addWidget(self.workspace_button)
        content_layout.addWidget(workspace)

        self.quick_title = QLabel(content)
        self.quick_title.setObjectName("homeSectionTitle")
        content_layout.addWidget(self.quick_title)
        self.cards_layout = QGridLayout()
        self.cards_layout.setHorizontalSpacing(14)
        self.cards_layout.setVerticalSpacing(14)
        for index, spec in enumerate(actions):
            card = _ActionCard(spec, self.localizer, content)
            self.cards_layout.addWidget(card, index // 2, index % 2)
            self._cards.append(card)
        content_layout.addLayout(self.cards_layout)

        self.workflow_title = QLabel(content)
        self.workflow_title.setObjectName("homeSectionTitle")
        content_layout.addWidget(self.workflow_title)
        steps = QHBoxLayout()
        steps.setSpacing(12)
        self._step_titles: list[QLabel] = []
        self._step_descriptions: list[QLabel] = []
        for number in range(1, 4):
            step = QFrame(content)
            step.setObjectName("homeStep")
            step_layout = QVBoxLayout(step)
            step_layout.setContentsMargins(16, 14, 16, 14)
            step_layout.setSpacing(5)
            badge = QLabel(str(number), step)
            badge.setObjectName("homeStepNumber")
            badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
            badge.setFixedSize(28, 28)
            title = QLabel(step)
            title.setObjectName("homeStepTitle")
            description = QLabel(step)
            description.setObjectName("homeStepDescription")
            description.setWordWrap(True)
            step_layout.addWidget(badge)
            step_layout.addWidget(title)
            step_layout.addWidget(description, 1)
            steps.addWidget(step, 1)
            self._step_titles.append(title)
            self._step_descriptions.append(description)
        content_layout.addLayout(steps)
        content_layout.addStretch(1)

        self.setStyleSheet(
            """
            QWidget#homePage,
            QWidget#homeContent,
            QScrollArea#homeScrollArea {
                background: palette(window);
                color: palette(window-text);
            }
            QLabel#homeEyebrow {
                color: palette(highlight);
                font-size: 11px;
                font-weight: 800;
                letter-spacing: 1px;
            }
            QLabel#homeTitle {
                color: palette(window-text);
                font-size: 28px;
                font-weight: 800;
            }
            QLabel#homeSubtitle {
                color: palette(window-text);
                font-size: 13px;
            }
            QFrame#homeWorkspaceCard {
                background: palette(alternate-base);
                border: 1px solid palette(mid);
                border-left: 4px solid palette(highlight);
                border-radius: 10px;
            }
            QLabel#homeWorkspaceCaption {
                color: palette(window-text);
                font-weight: 750;
            }
            QLabel#homeWorkspaceValue {
                color: palette(window-text);
            }
            QLabel#homeSectionTitle {
                color: palette(window-text);
                font-size: 17px;
                font-weight: 750;
                margin-top: 2px;
            }
            QFrame#homeActionCard,
            QFrame#homeStep {
                background: palette(base);
                border: 1px solid palette(mid);
                border-radius: 10px;
            }
            QFrame#homeActionCard[primary="true"] {
                background: palette(alternate-base);
                border: 1px solid palette(highlight);
            }
            QFrame#homeActionCard:hover {
                border-color: palette(highlight);
            }
            QWidget#homePage QToolButton {
                min-height: 36px;
                padding: 6px 12px;
                border: 1px solid palette(mid);
                border-radius: 8px;
                background: palette(button);
                color: palette(button-text);
                font-weight: 700;
                text-align: left;
            }
            QWidget#homePage QToolButton:hover {
                background: palette(midlight);
                border-color: palette(highlight);
            }
            QWidget#homePage QToolButton:pressed {
                background: palette(highlight);
                color: palette(highlighted-text);
            }
            QWidget#homePage QToolButton:focus {
                border: 2px solid palette(highlight);
                padding: 5px 11px;
            }
            QWidget#homePage QToolButton:disabled {
                color: palette(mid);
                background: palette(window);
            }
            QLabel#homeActionDescription,
            QLabel#homeStepDescription {
                color: palette(window-text);
            }
            QLabel#homeStepNumber {
                color: palette(highlighted-text);
                background: palette(highlight);
                border-radius: 14px;
                font-weight: 800;
            }
            QLabel#homeStepTitle {
                color: palette(window-text);
                font-weight: 750;
            }
            QScrollArea#homeScrollArea QScrollBar:vertical {
                width: 13px;
                margin: 2px;
                border: none;
                background: transparent;
            }
            QScrollArea#homeScrollArea QScrollBar::handle:vertical {
                min-height: 40px;
                margin: 1px;
                border: 1px solid palette(mid);
                border-radius: 6px;
                background: palette(mid);
            }
            QScrollArea#homeScrollArea QScrollBar::handle:vertical:hover {
                border-color: palette(highlight);
                background: palette(highlight);
            }
            QScrollArea#homeScrollArea QScrollBar::add-line:vertical,
            QScrollArea#homeScrollArea QScrollBar::sub-line:vertical {
                height: 0;
                background: transparent;
                border: none;
            }
            QScrollArea#homeScrollArea QScrollBar::add-page:vertical,
            QScrollArea#homeScrollArea QScrollBar::sub-page:vertical {
                background: transparent;
            }
            """
        )
        self.retranslate(language)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802
        if watched is self.scroll_area.viewport() and event.type() is QEvent.Type.Resize:
            viewport_width = self.scroll_area.viewport().width()
            if viewport_width > 0:
                content_width = min(1180, viewport_width)
                self.content.setFixedWidth(content_width)
                self.drilling_animation.setVisible(viewport_width >= 820)
                self._schedule_background_artwork(viewport_width)
                self._relayout_cards(viewport_width)
        return super().eventFilter(watched, event)

    def _schedule_background_artwork(self, viewport_width: int) -> None:
        self._background_artwork_viewport_width = viewport_width
        viewport = self.scroll_area.viewport()
        side_margin = max(0, (viewport_width - min(1180, viewport_width)) // 2)
        if side_margin < 170 or viewport.height() < 360:
            self._background_artwork_timer.stop()
            self.background_art.hide()
            return
        self._background_artwork_timer.start()

    def _apply_background_artwork_layout(self) -> None:
        viewport_width = self._background_artwork_viewport_width
        viewport = self.scroll_area.viewport()
        side_margin = max(0, (viewport_width - min(1180, viewport_width)) // 2)
        if side_margin < 170 or viewport.height() < 360:
            self.background_art.hide()
            return

        artwork_width = min(260, max(170, side_margin - 16))
        artwork_height = max(420, viewport.height())
        target_size = (artwork_width, artwork_height)
        if target_size != self._background_artwork_render_size:
            self.background_art.setPixmap(
                home_background_pixmap(artwork_width, artwork_height)
            )
            self._background_artwork_render_size = target_size
        self.background_art.setGeometry(
            8,
            0,
            artwork_width,
            viewport.height(),
        )
        self.background_art.lower()
        self.background_art.show()


    def _relayout_cards(self, viewport_width: int) -> None:
        columns = 3 if viewport_width >= 1080 else 2 if viewport_width >= 720 else 1
        for column in range(3):
            self.cards_layout.setColumnStretch(column, 1 if column < columns else 0)
        for index, card in enumerate(self._cards):
            self.cards_layout.addWidget(card, index // columns, index % columns)

    def set_workspace_dataset(self, dataset_name: str | None) -> None:
        self._dataset_name = dataset_name
        self._update_workspace_text()

    def retranslate(self, language: AppLanguage) -> None:
        self.language = language
        self.localizer = Localizer.create(language)
        self.eyebrow.setText(self.localizer.text("home.eyebrow"))
        self.title.setText(APPLICATION_DISPLAY_NAME)
        self.subtitle.setText(self.localizer.text("home.subtitle"))
        self.workspace_caption.setText(self.localizer.text("home.workspace_caption"))
        self.quick_title.setText(self.localizer.text("home.quick_actions"))
        self.workflow_title.setText(self.localizer.text("home.workflow"))
        for card in self._cards:
            card.retranslate(self.localizer)
        for index, (title, description) in enumerate(
            zip(self._step_titles, self._step_descriptions, strict=True), start=1
        ):
            title.setText(self.localizer.text(f"home.step{index}.title"))
            description.setText(self.localizer.text(f"home.step{index}.description"))
        self._update_workspace_text()

    def _update_workspace_text(self) -> None:
        if self._dataset_name:
            self.workspace_value.setText(
                self.localizer.text("home.workspace_ready", dataset=self._dataset_name)
            )
        else:
            self.workspace_value.setText(self.localizer.text("home.workspace_empty"))
