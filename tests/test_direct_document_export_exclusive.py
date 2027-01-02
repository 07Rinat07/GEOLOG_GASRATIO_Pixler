"""Direct file writers obey no-replace even after rendering starts."""
from __future__ import annotations

from functools import partial
import tempfile
from pathlib import Path

import pytest
from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtWidgets import QLabel
from PySide6.QtGui import QImageWriter

from geoworkbench.data.report_document_export import export_report_docx, export_report_html
from geoworkbench.data.visualization_export import (
    VisualizationExportError, export_widget_page_image, export_widget_pdf, export_widget_png, export_widget_svg,
)
from geoworkbench.printing.print_job import PrintOutputFormat
from test_report_document_export import _resolved_report

FORMATS = ('docx', 'html', 'png-screen', 'svg', 'pdf', 'png', 'jpeg', 'tiff', 'bmp', 'webp')
ORIGINAL = b'other writer created this file while rendering'


@pytest.mark.parametrize('kind', FORMATS)
@pytest.mark.parametrize('overwrite', [False, True])
def test_direct_export_respects_late_destination(qapp, tmp_path, monkeypatch, kind, overwrite):
    suffix = '.png' if kind == 'png-screen' else f'.{kind}' if kind in ('docx', 'html') else PrintOutputFormat(kind).suffix
    target = tmp_path / ('output' + suffix)
    mkstemp = tempfile.mkstemp
    created = []

    def competing_file(*args, **kwargs):
        descriptor, name = mkstemp(*args, **kwargs)
        if kwargs.get('prefix') == f'.{target.name}.':
            with target.open('xb') as stream:
                stream.write(ORIGINAL)
            created.append(Path(name))
        return descriptor, name

    monkeypatch.setattr(tempfile, 'mkstemp', competing_file)
    widget = None
    try:
        if kind in ('docx', 'html'):
            dataset, report = _resolved_report()
            writer = export_report_docx if kind == 'docx' else export_report_html
            export = partial(writer, dataset, target, report, overwrite=overwrite)
        else:
            widget = QLabel('Synthetic chart')
            widget.resize(240, 160)
            widget.show()
            qapp.processEvents()
            if kind == 'png-screen':
                export = partial(export_widget_png, widget, target, overwrite=overwrite)
            elif kind == 'svg':
                export = partial(export_widget_svg, widget, target, overwrite=overwrite)
            elif kind == 'pdf':
                export = partial(export_widget_pdf, widget, target, overwrite=overwrite, dpi=96)
            else:
                export = partial(export_widget_page_image, widget, target, output_format=PrintOutputFormat(kind), overwrite=overwrite, dpi=96)
                formats = {bytes(value).lower() for value in QImageWriter.supportedImageFormats()}
                if PrintOutputFormat(kind).qt_image_format.lower() not in formats:
                    # Some Linux Qt builds lack TIFF. Exercise the real
                    # unsupported-format refusal; no staging or target may appear.
                    with pytest.raises(VisualizationExportError):
                        export()
                    assert not target.exists() and not created
                    assert not list(tmp_path.iterdir())
                    return
        if overwrite:
            assert export() == target
            assert target.read_bytes() != ORIGINAL
        else:
            with pytest.raises(FileExistsError):
                export()
            assert target.read_bytes() == ORIGINAL
        assert len(created) == 1
        assert set(tmp_path.iterdir()) == {target}
    finally:
        if widget is not None:
            widget.close()
            widget.deleteLater()
            QCoreApplication.sendPostedEvents(widget, QEvent.Type.DeferredDelete)
