from __future__ import annotations

from pathlib import Path

import pytest

from geoworkbench.services.localization import AppLanguage
from scripts import run_tests

ROOT = Path(__file__).resolve().parents[1]


def _read(relative: str) -> str:
    return (ROOT / relative).read_text(encoding="utf-8")


def test_dev_dependencies_include_async_pytest_plugin() -> None:
    """Async ETP tests must be runnable in a clean editable installation."""

    assert '"pytest-asyncio>=0.23"' in _read("pyproject.toml")


def test_isolated_runner_explicitly_loads_async_plugin() -> None:
    """Disabling global plugin autoload must not disable project async tests."""

    source = _read("scripts/run_tests.py")
    assert 'PYTEST_DISABLE_PLUGIN_AUTOLOAD' in source
    assert '"pytest_asyncio.plugin"' in source


def test_testing_guide_uses_the_project_runner_for_full_gate() -> None:
    """The current guide must point to the runner that owns plugin isolation."""

    assert "python scripts/run_tests.py -p no:cacheprovider" in _read("docs/TESTING.md")


def test_headless_runner_only_suppresses_known_missing_desktop_dependencies() -> None:
    """Reduced CI must not hide arbitrary collection errors."""

    source = _read("scripts/run_headless_tests.py")
    assert 'OPTIONAL_DESKTOP_MODULES = frozenset({"PySide6", "pyqtgraph", "lasio"})' in source
    assert "Unexpected collection failures" in source
    assert "pytest_asyncio.plugin" in source


@pytest.mark.parametrize("status", [1, 0xC0000005, -1073741819])
def test_child_failure_reports_selector_and_preserves_exit_status(monkeypatch, capsys, status):
    from subprocess import CompletedProcess

    monkeypatch.setattr(
        run_tests.subprocess, "run", lambda *args, **kwargs: CompletedProcess([], status)
    )
    result = run_tests._run_child([], ["tests/example.py::test_case"], {})
    assert result == status
    error = capsys.readouterr().err
    assert f"exit={status}" in error
    assert f"0x{status & 0xFFFFFFFF:08X}" in error
    assert "tests/example.py::test_case" in error


def test_successful_child_does_not_report_failure(monkeypatch, capsys):
    from subprocess import CompletedProcess

    monkeypatch.setattr(
        run_tests.subprocess, "run", lambda *args, **kwargs: CompletedProcess([], 0)
    )
    assert run_tests._run_child([], ["tests/example.py::test_case"], {}) == 0
    assert capsys.readouterr().err == ""


@pytest.mark.parametrize(
    "filename", ["test_session_safety.py", "test_masterlog_header_dialog.py",
                 "test_navigation_organization.py", "test_main_window_visible_depth_refresh.py",
                 "test_track_resize.py",
                 "test_tabular_export_output_language.py",
                 "test_geodata_depth_workspace.py", "test_gas_viewport_hotpath.py",
                 "test_gas_ratio_word_page_orientation.py", "test_generic_report_control.py", "test_interval_statistics_overlay_widget.py", "test_tablet_plot_close_order.py", "test_report_document_control.py",
                 "test_report_author_symbol_editor.py", "test_value_flag_print_selection.py",
                 "test_masterlog_columns_dialog.py"]
)
def test_native_dialog_cases_run_in_single_test_processes(filename: str) -> None:
    """Native-sensitive dialogs must run once each without a shared Qt heap."""

    path = Path("tests") / filename
    nodes = run_tests._top_level_test_nodes(path)

    assert path.as_posix() in run_tests._FORCED_NATIVE_BATCH_FILES
    assert path.as_posix() in run_tests._SINGLE_TEST_PROCESS_FILES
    batches = [
        selectors
        for batch_path, selectors in run_tests._heavy_test_batches((path,))
        if batch_path == path.as_posix()
    ]
    assert len(batches) == len(nodes)
    assert all(len(selectors) == 1 for selectors in batches)
    assert tuple(selector for batch in batches for selector in batch) == nodes
    assert run_tests._test_file_shards(1, (path,)) == ()


def test_word_ui_language_orientation_cases_use_separate_native_processes() -> None:
    """Preserve all six real Qt scenarios, one per process in Windows CI."""
    path = Path("tests/test_gas_ratio_word_page_orientation.py")
    selectors = run_tests._top_level_test_nodes(path)
    cases = tuple(selector for selector in selectors if "::test_word_handoff_" in selector)
    assert len(cases) == 6
    assert {case.rsplit("::test_word_handoff_", 1)[1] for case in cases} == {
        f"{orientation}_{language}"
        for orientation in ("portrait", "landscape")
        for language in ("ru", "kk", "en")
    }
    batches = run_tests._heavy_test_batches((path,))
    assert all(len(selectors) == 1 for _, selectors in batches)
    assert all((path.as_posix(), (case,)) in batches for case in cases)


def test_workspace_focus_language_cases_use_separate_native_processes() -> None:
    path = Path("tests/test_tablet_workspace_focus.py")
    selector = f"{path.as_posix()}::test_tablet_workspace_focus_restores_chrome_and_keeps_form_editing"
    assert run_tests._test_file_shards(1, (path,)) == ()
    assert run_tests._heavy_test_batches((path,)) == tuple(
        (path.as_posix(), (f"{selector}[{language.value}]",)) for language in AppLanguage
    )


def test_forced_native_unittest_case_keeps_separate_native_process(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Non-Test-named unittest cases are discovered and isolated individually."""
    path = tmp_path / "test_widget_case.py"
    path.write_text(
        "import unittest\n"
        "class WidgetCase(unittest.TestCase):\n"
        "    def test_widget_setup(self):\n"
        "        assert True\n",
        encoding="utf-8",
    )
    expected = f"{path.as_posix()}::WidgetCase::test_widget_setup"
    assert run_tests._top_level_test_nodes(path) == (expected,)
    monkeypatch.setattr(
        run_tests, "_FORCED_NATIVE_BATCH_FILES", frozenset({path.as_posix()})
    )
    assert run_tests._heavy_test_batches((path,)) == (
        (path.as_posix(), (expected,)),
    )
    assert run_tests._test_file_shards(1, (path,)) == ()


def test_mixed_pytest_and_nonstandard_unittest_classes_are_not_dropped(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """An AST-visible pytest function must not hide a unittest TestCase."""
    path = tmp_path / "test_mixed_native.py"
    path.write_text(
        "import unittest\n"
        "def test_regular():\n"
        "    assert True\n"
        "class WidgetCase(unittest.TestCase):\n"
        "    def test_widget_setup(self):\n"
        "        self.assertTrue(True)\n",
        encoding="utf-8",
    )
    selected = (
        f"{path.as_posix()}::test_regular",
        f"{path.as_posix()}::WidgetCase::test_widget_setup",
    )
    assert run_tests._top_level_test_nodes(path) == selected
    monkeypatch.setattr(
        run_tests, "_FORCED_NATIVE_BATCH_FILES", frozenset({path.as_posix()})
    )
    # Production forces every native test file into the single-test set too.
    # Mirror that invariant for the temporary path in this contract test.
    monkeypatch.setattr(
        run_tests, "_SINGLE_TEST_PROCESS_FILES", frozenset({path.as_posix()})
    )
    assert run_tests._heavy_test_batches((path,)) == (
        (path.as_posix(), (selected[0],)),
        (path.as_posix(), (selected[1],)),
    )
    assert run_tests._test_file_shards(1, (path,)) == ()


def test_empty_forced_native_module_still_runs_for_pytest_collection_failure(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    path = tmp_path / "test_no_cases.py"
    path.write_text("VALUE = 1\n", encoding="utf-8")
    monkeypatch.setattr(
        run_tests, "_FORCED_NATIVE_BATCH_FILES", frozenset({path.as_posix()})
    )
    assert run_tests._heavy_test_batches((path,)) == (
        (path.as_posix(), (path.as_posix(),)),
    )


def test_native_selection_preserves_inherited_test_methods(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A child class must not lose inherited pytest/unittest test methods."""
    path = tmp_path / "test_inherited_native.py"
    path.write_text(
        "import unittest\n"
        "def test_regular():\n"
        "    assert True\n"
        "class WidgetBase(unittest.TestCase):\n"
        "    def test_base(self):\n"
        "        self.assertTrue(True)\n"
        "class WidgetChild(WidgetBase):\n"
        "    def test_local(self):\n"
        "        self.assertTrue(True)\n"
        "class PlainBase:\n"
        "    def test_reused(self):\n"
        "        assert True\n"
        "class TestPlainChild(PlainBase):\n"
        "    def test_own(self):\n"
        "        assert True\n",
        encoding="utf-8",
    )
    prefix = path.as_posix()
    selected = (
        f"{prefix}::test_regular",
        f"{prefix}::WidgetBase::test_base",
        f"{prefix}::WidgetChild::test_base",
        f"{prefix}::WidgetChild::test_local",
        f"{prefix}::TestPlainChild::test_reused",
        f"{prefix}::TestPlainChild::test_own",
    )
    assert run_tests._top_level_test_nodes(path) == selected
    monkeypatch.setattr(
        run_tests, "_FORCED_NATIVE_BATCH_FILES", frozenset({prefix})
    )
    monkeypatch.setattr(
        run_tests, "_SINGLE_TEST_PROCESS_FILES", frozenset({prefix})
    )
    assert run_tests._heavy_test_batches((path,)) == tuple(
        (prefix, (selector,)) for selector in selected
    )
    assert run_tests._test_file_shards(1, (path,)) == ()


def test_hung_native_child_is_failed_and_terminated(monkeypatch, tmp_path, capfd):
    """Exercise a real child that emits an abort diagnostic but does not exit."""
    marker = tmp_path / "completed.txt"
    script = tmp_path / "hung_child.py"
    script.write_text(
        "import pathlib, sys, time\n"
        "print('synthetic native abort diagnostic', file=sys.stderr, flush=True)\n"
        "time.sleep(5)\n"
        f"pathlib.Path({str(marker)!r}).write_text('not terminated')\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(run_tests, "__file__", str(script))
    monkeypatch.setattr(run_tests, "_CHILD_TIMEOUT_SECONDS", 2, raising=False)
    result = run_tests._run_child([], ["tests/example.py::test_native_case"], dict(run_tests.os.environ))
    error = capfd.readouterr().err
    assert result == 124
    assert not marker.exists()
    assert "synthetic native abort diagnostic" in error
    assert "timeout" in error.lower()
    assert "2s" in error
    assert "tests/example.py::test_native_case" in error


@pytest.mark.parametrize("stage", ["shard", "native-batch"])
def test_timeout_fails_gate_without_running_later_children(monkeypatch, capsys, stage):
    from subprocess import CompletedProcess, TimeoutExpired

    regular = (("tests/first.py",), ("tests/second.py",)) if stage == "shard" else ()
    batches = (("tests/native.py", ("tests/native.py::test_first",)),
               ("tests/native.py", ("tests/native.py::test_second",)))
    monkeypatch.setattr(run_tests, "_all_test_files", lambda: ())
    monkeypatch.setattr(run_tests, "_test_file_shards", lambda *args: regular)
    monkeypatch.setattr(run_tests, "_heavy_test_batches", lambda *args: batches)
    calls = []

    def hung_then_success(command, **kwargs):
        calls.append((command, kwargs))
        if len(calls) == 1:
            raise TimeoutExpired(command, kwargs.get("timeout", 900))
        return CompletedProcess(command, 0)

    monkeypatch.setattr(run_tests.subprocess, "run", hung_then_success)
    assert run_tests._run_isolated_shards([]) == 124
    assert len(calls) == 1
    assert calls[0][1]["timeout"] == 900
    assert calls[0][0][-1] == ("tests/first.py" if stage == "shard" else "tests/native.py::test_first")
    assert "timeout" in capsys.readouterr().err.lower()

@pytest.mark.parametrize(
    "filename,prefix,expected_suffixes",
    [
        ("test_linked_fit_graph_density.py", "test_linked_fit_density_",
         {"a4_first_page", "a4_every_page", "a3_first_page", "a3_every_page"}),
        ("test_print_header_variant_handoff.py", "test_print_center_linked_pdf_",
         {"a4_fit", "a4_actual_every_page", "a3_fit", "a3_actual_every_page"}),
        ("test_linked_fit_graph_density.py", "test_linked_vertical_overlap_",
         {"a4_fit", "a4_actual_size", "a3_fit", "a3_actual_size"}),
        ("test_linked_fit_graph_density.py", "test_linked_fit_overlap_density_",
         {"a4_every_page"}),
        ("test_vertical_print_overlap.py", "test_real_tablet_planner_",
         {"preserves_requested_vertical_overlap"}),
    ],
)
def test_linked_print_matrix_runs_all_media_modes_in_separate_native_children(
    filename, prefix, expected_suffixes,
):
    path = Path("tests") / filename
    nodes = run_tests._top_level_test_nodes(path)
    matrix_nodes = [node for node in nodes if "::" + prefix in node]
    assert {node.split("::" + prefix)[1] for node in matrix_nodes} == expected_suffixes
    assert run_tests._test_file_shards(1, (path,)) == ()
    batches = run_tests._heavy_test_batches((path,))
    assert batches == tuple((path.as_posix(), (node,)) for node in nodes)
