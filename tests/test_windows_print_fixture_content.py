from pathlib import Path

import fitz
import pytest

from tools.windows_release_matrix import (
    AUTOMATED_CASES,
    _fixture_slice_centers,
    _run_case,
    _validate_fixture_pdf_text,
)


@pytest.mark.parametrize(
    "case", [case for case in AUTOMATED_CASES if case.widget_kind != "tablet"],
    ids=lambda case: case.case_id,
)
def test_full_print_fixture_renders_all_text_and_continuation_pages(qapp, tmp_path: Path, case):
    result = _run_case(qapp, case, tmp_path)
    assert result.status == "passed", result.error
    pdf_path = tmp_path / result.pdf_path
    # Re-open the actual emitted PDF; not merely a screen screenshot.
    _validate_fixture_pdf_text(pdf_path, case)
    if case.scale_mode == "actual_size":
        assert result.page_count == len(_fixture_slice_centers(case))
        assert result.page_count >= 2
        # A complete leading page does not excuse missing later content.
        with fitz.open(pdf_path) as damaged:
            last = damaged[-1]
            matches = last.search_for(f"TEST SLICE {len(damaged):02d}")
            assert matches
            for rect in matches:
                last.add_redact_annot(rect)
            last.apply_redactions()
            damaged_path = tmp_path / "missing-last-marker.pdf"
            damaged.save(damaged_path)
        with pytest.raises(RuntimeError, match="lost expected horizontal continuation markers"):
            _validate_fixture_pdf_text(damaged_path, case)
    # A valid but content-incomplete PDF must not satisfy acceptance.
    with fitz.open() as missing:
        for _ in range(result.page_count):
            page = missing.new_page()
            page.insert_text((50, 50), "Valid PDF without the required content")
        incomplete_path = tmp_path / "incomplete.pdf"
        missing.save(incomplete_path)
    with pytest.raises(RuntimeError, match="lost acceptance fixture text"):
        _validate_fixture_pdf_text(incomplete_path, case)


def test_horizontal_continuation_is_not_filtered_out_of_windows_gate():
    workflow = Path(".github/workflows/release-gate.yml").read_text(encoding="utf-8")
    assert "matrix.AUTOMATED_CASES =" not in workflow
    assert "if case.case_id !=" not in workflow
    assert "tools/windows_release_matrix.py `" in workflow
