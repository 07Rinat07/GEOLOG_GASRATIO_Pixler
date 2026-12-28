# Экспорт отчётов

## Реализованный паспорт текущих экспортов

Начиная с 0.7.34 Print Center, прямой PNG/SVG/PDF, Masterlog PDF и интерпретационный PDF
создают детерминированный JSON-sidecar. Он фиксирует exact interval/channel values, source
fingerprints, semantic bindings/UOM, formula versions, form revision, language и render settings.
Это действующий provenance-слой. Начиная с 0.7.36 общая `ReportDefinition` использует этот же
контракт: sidecar содержит canonical definition payload и его SHA-256 вместе с фактически
разрешённым интервалом. Подробнее: [REPORT_DEFINITION.md](REPORT_DEFINITION.md) и
[REPORT_PASSPORT.md](REPORT_PASSPORT.md).

## Coverage в 0.7.37

`ResolvedReportDefinition` содержит coverage для каждого запрошенного канала. CSV сохраняет
реальный ноль как `0`, missing sample как пустую ячейку, а unavailable channel как `#N/A`. XLSX
дополнительно публикует availability/observed/zeros/missing/coverage на листе `Parameters`.
JSON, Parquet и Report Passport schema v4 используют тот же headless-контракт. Подробнее:
[COVERAGE_MODEL.md](COVERAGE_MODEL.md).

## Печатная модель 0.7.38

Print Center использует один media/scale contract для A4/A3/custom/roll. Fit создаёт одну горизонтальную страницу; 100% сохраняет ширину формы при reference DPI 96 и создаёт нумерованные продолжения. PDF и физический принтер являются одним многостраничным документом, raster/SVG — нумерованными файлами. Report Passport schema v4 подписывает scale mode и overlap. Подробнее: [PRINT_MEDIA_MODEL.md](PRINT_MEDIA_MODEL.md).


## Восстанавливаемая запись output в 0.7.39

PDF, постраничные изображения/SVG, CSV/XLSX, Masterlog и интерпретационный PDF формируются в staging и фиксируются вместе с passport schema v4. Output bytes получают fingerprint до установки; rollback восстанавливает предыдущую пару. См. [транзакцию output](REPORT_OUTPUT_TRANSACTION.md).

## DOCX и HTML в 0.7.40

DOCX и self-contained HTML получают один `ResolvedReportDefinition`, его точные row indices и
Coverage snapshots. Реальный ноль выводится как `0`, missing sample как `—`, unavailable channel
как `#N/A`. Оба файла создаются в staging, подписываются Report Passport schema v4 по фактическим
байтам и устанавливаются recoverable filesystem-транзакцией. См. [DOCX_HTML_EXPORT.md](DOCX_HTML_EXPORT.md).

## Ссылочный PDF интерпретации: точечные карточки (28.12.2026, на проверке)

Согласно этапу D плана INTERP-OUTPUT-PRESENT-01, карточка после подтверждения состава
и привязки показывает фактическую глубину точного отсчёта с единицей, измеренный ноль
и отсутствующее значение отдельно. При отсутствии единственной точной строки указывает
причину (пропуск либо неоднозначная глубина) и ключи явно запрошенных каналов.
Нет подстановки ближайших отсчётов и чтения новых данных. Проверки итогового PDF —
RU/KK/EN. Полная приёмка интерактивных OCG/Acrobat Reader остаётся открытой.

### Контроль ссылочного PDF перед публикацией (28.12.2026)

Согласно этапу D плана INTERP-OUTPUT-PRESENT-01, после повторного открытия
сгенерированного ссылочного PDF сверяются состав и координаты переходов,
начальная позиция и масштаб назначения. Отклоняются дополнительные действия
документа, страниц и ссылок, непустое дерево имён, вложения, формы, закладки,
слои и аннотации вне плановых ссылок. Это проверка контракта собственного
ссылочного экспорта, не универсальная очистка сторонних PDF. Режим OCG и
ручная приёмка Acrobat Reader остаются отдельными задачами.
