#!/usr/bin/env python3
"""Run the project test suite in isolated, headless Qt processes.

Unrelated pytest plugins installed globally are intentionally disabled because
tracing or async plugins from the host environment can own native threads during
Qt teardown. The project-owned pytest-asyncio plugin is loaded explicitly so ETP
coroutine tests remain part of the isolated suite.

On Windows the complete suite is split into small contiguous file shards. Test
files with many Qt scenarios are additionally split into batches of test
functions. Every test is still executed, while each batch receives a fresh
QApplication and fresh native Qt resources. This prevents an unrelated
Windows offscreen-backend access violation after hundreds of GUI objects have
already been created and disposed.
"""

from __future__ import annotations

import ast
from collections.abc import Sequence
import os
from pathlib import Path
import subprocess
import sys


_CHILD_FLAG = "--geolog-single-shard"
_DEFAULT_WINDOWS_SHARDS = 16
# The previous completed Windows gate had a maximum child interval of 206s.
# A hung child must fail the gate well before the 120-minute job timeout.
_CHILD_TIMEOUT_SECONDS = 15 * 60
_CHILD_TIMEOUT_EXIT = 124
_NATIVE_HEAVY_TEST_THRESHOLD = 24
_NATIVE_TEST_BATCH_SIZE = 4
_WORKSPACE_FOCUS_TEST_PATH = "tests/test_tablet_workspace_focus.py"
_FORCED_NATIVE_BATCH_FILES = frozenset(
    {
        # Windows offscreen runs can fail when successive geology dialog tests
        # share one QApplication. Run each test function and its parameters in
        # a fresh process.
        "tests/test_adaptive_geology_dialogs.py",
        "tests/test_button_animation.py",
        "tests/test_calcimetry_description_presentation.py",
        "tests/test_canvas_object_transfer_dialog.py",
        "tests/test_canvas_object_transfer_mainwindow.py",
        "tests/test_curve_view_editing.py",
        "tests/test_daily_las_growth_autosave.py",
        "tests/test_main_window_normalized_gas_tablet.py",
        # Windows Release Gate #2781 crashed with 0xC0000005 in pyqtgraph
        # ViewBoxMenu.__init__ when gas viewport hotpath tests followed many
        # unrelated Qt report/dialog tests in a shared process. Run the exact
        # viewport assertions in a fresh Qt process, not as a skipped test.
        "tests/test_gas_viewport_hotpath.py",
        # Run 38433521074 aborted in ViewBoxMenu.__init__ while constructing
        # the geodata tablet after earlier Qt report cases. Retain every test
        # in a fresh process; a native crash is still a failing child status.
        "tests/test_geodata_depth_workspace.py",
        # Runs 45448225906 and 45457655166 crashed in ViewBoxMenu during
        # MainWindow construction in shared Windows Qt shards. Run each
        # test function in its own process with all parameter variants.
        "tests/test_gis_archie_tablet_handoff.py",
        "tests/test_gis_profile_tablet_navigation.py",
        # PR #708 / run 39908137560 aborted with 0xC0000005 inside
        # pyqtgraph PlotItem.__init__ in test_grid_renderer after prior
        # unrelated Qt tests shared the Windows offscreen shard. Keep all
        # actual grid geometry and PlotWidget assertions mandatory, but
        # construct each Qt plot in a fresh child process. Native #544 root
        # cause remains under investigation; native child failures still fail.
        "tests/test_grid_renderer.py",
        # Release gate 38304058011 aborted in ViewBoxMenu construction after
        # earlier report/Qt cases in the shared shard. Keep each overlay case
        # mandatory, but construct MainWindow with a fresh native Qt heap.
        "tests/test_interval_statistics_overlay_widget.py",
        # Release gate 38324037518 aborted while constructing MainWindow's
        # ViewBoxMenu before this lifecycle assertion ran in the shared shard.
        "tests/test_tablet_plot_close_order.py",
        # Main 49022468698 aborted in ViewBoxMenu on the third workspace-focus
        # language case. Each language needs its own native Qt process.
        _WORKSPACE_FOCUS_TEST_PATH,
        # Main run 38964585485 aborted in PlotItem menu construction when
        # track resize followed unrelated Qt cases in a shared shard. Keep
        # both resize tests mandatory with a fresh native heap per function.
        "tests/test_track_resize.py",
        # PR #682 / run 39321437752 aborted in ViewBoxMenu construction on
        # MainWindow reopen after unrelated tablet tests in a shared shard.
        # Retain the real six-format/language assertions with a fresh Qt heap.
        "tests/test_tabular_export_output_language.py",
        "tests/test_las3_pilot_entrypoint.py",
        "tests/test_las3_modal_reopen_acceptance.py",
        # Depth reset also hit PlotItem.__init__ access violation after earlier
        # MainWindow scenarios in the Windows offscreen shard.
        "tests/test_main_window_visible_depth_refresh.py",
        # After successive tablet/lithology dialog cases, the Windows offscreen
        # backend aborted with 0xC0000374 while enumerating top-level widgets
        # in the autouse cleanup fixture. Retain all cases but give each one a
        # fresh process, so unrelated native Qt lifetimes cannot accumulate.
        "tests/test_lithology_drag_editor.py",
        # Main 39734481784 aborted in ViewBoxMenu while localization followed
        # lithology/dialog cases in a shared shard. Keep both the new review
        # scenarios and shell localization assertions in fresh Qt processes.
        "tests/test_lithology_mapping_dialog.py",
        "tests/test_localization.py",
        # Previous Windows Quality gate crashed with native heap corruption
        # (0xC0000374) in the Qt cleanup fixture after report DOCX footer
        # cases shared a process with earlier GUI tests. Give these cases a
        # clean subprocess without changing or skipping any assertions.
        "tests/test_report_document_control_docx_footer.py",
        # PR #741: Windows 0xC0000005 during GC in a mixed Qt/Office shard.
        # Exercise each Word orientation and generic Office test function in
        # a fresh Windows Qt process; no assertions or failure exits are masked.
        "tests/test_gas_ratio_word_page_orientation.py",
        "tests/test_generic_report_control.py",
        # 39081611121: UI→Word acceptance stopped in a shared Qt shard even
        # with a bounded faulthandler. Retain every RU/KK/EN and stale-source
        # assertion, with a fresh QApplication/native heap per test function.
        "tests/test_interpretation_method_comparison_ui_docx_handoff.py",
        "tests/test_interpretation_method_comparison_ui_xlsx_handoff.py",
        # Real Qt report/export dialogs retain native lifetime after each PDF
        # variant; run every scenario with a fresh native heap (#544).
        "tests/test_interpretation_method_comparison_ui_pdf_handoff.py",
        # Native Qt spooler/driver-dialog lifetimes must be isolated (#544).
        "tests/test_interpretation_method_comparison_ui_print_handoff.py",
        # Qt modeless geology-evidence dialogs are isolated by test function (#544).
        "tests/test_interpretation_geology_evidence_operator_ui.py",
        # Signed PySide6 QPdfWriter source-evidence tests isolate native PDF handles.
        "tests/test_interpretation_geology_evidence_signed_pdf.py",
        # Production Qt dialog + signed PDF output are native-heavy (#544).
        "tests/test_interpretation_geology_evidence_ui_pdf_handoff.py",
        "tests/test_interpretation_geology_evidence_ui_word_handoff.py",
        "tests/test_interpretation_geology_excel_workflow.py",
        "tests/test_interpretation_geology_print_workflow.py",
        # Real HTML/PDF/DOCX/XLSX acceptance owns Qt and Office native objects;
        # isolate each case due to the known Windows native lifecycle issue #544.
        "tests/test_interpretation_method_comparison_cross_format_acceptance.py",
        # Release gate 38384970034 hit native heap corruption while enumerating
        # top-level Qt roots after shared report/editor cases. Retain all tests
        # in fresh processes, following the existing native report isolation.
        "tests/test_report_document_control.py",
        "tests/test_report_author_symbol_editor.py",
        # Main CI38508677789 and an exact local 314-case shard replay hit
        # 0xC0000374 while enumerating Qt roots after VALUE scene/dialog cases.
        # Keep these assertions mandatory with a fresh native heap per function.
        "tests/test_value_flag_print_selection.py",
        # Release gate 38660462254 aborted with Windows heap corruption
        # (0xC0000374) in close_qt_windows_after_test immediately after
        # test_print_selection_preserves_individual_choice_under_global_switch.
        # Keep every VALUE persistence assertion, but isolate each function's
        # Qt lifetime so the next test never inherits damaged native state.
        "tests/test_value_flag_persist_selection.py",
        # MainWindow navigation hit 0xC0000005 in PlotItem.__init__ after
        # earlier dialogs/scenes in a large Windows offscreen shard.
        "tests/test_navigation_organization.py",
        "tests/test_session_safety.py",
        "tests/test_multipage_unicode_print.py",
        "tests/test_masterlog_curve_mapping_dialog.py",
        # Covers real PDF generation and a Qt dialog; isolate native objects
        # from unrelated report/plot tests in the Windows offscreen runner.
        "tests/test_pdf_chart_page_density.py",
        # The linked print matrix expands to 240 real PDF/Qt printer cases.
        # Windows run 52867061177 already spent 535s in its shared handoff
        # shard before expansion. Run each explicit A4/A3 placement/scale
        # function (30 variants) in a fresh native child; all assertions stay
        # mandatory and any native failure remains visible.
        "tests/test_linked_fit_graph_density.py",
        "tests/test_print_header_variant_handoff.py",
        # Real overlapping QPdfWriter/QPrinter documents use a bounded native child.
        "tests/test_vertical_print_overlap.py",
        # Windows offscreen Qt can corrupt the native heap when header scenes
        # share a process with earlier dialogs (0xC0000374 during widget.hide).
        # Main 726a22f / Release Gate 42462681087 aborted with Qt heap corruption
        # (0xC0000374) in the autouse window-hiding fixture immediately after
        # Masterlog column dialog tests shared a large unrelated Qt shard.
        # Preserve every Masterlog assertion, but give each test a fresh native
        # QApplication/heap instead of inheriting earlier GUI lifetime state.
        # This is containment, not a root-cause fix for #544.
        "tests/test_masterlog_columns_dialog.py",
        "tests/test_masterlog_header_dialog.py",
        "tests/test_well_update_workflow.py",
        "tests/test_widget_print.py",
        "tests/test_wits0_capture.py",
        # PR #709 / run 39924194284 aborted with 0xC0000005 in
        # pyqtgraph ViewBoxMenu.__init__ while constructing WITS0 live view
        # during capture-dialog tests in a shared Windows offscreen shard.
        # Keep all capture dialog assertions, but isolate each test's native
        # QApplication/PlotWidget lifetime. Root cause of #544 is unproven.
        "tests/test_wits0_capture_dialog.py",
        "tests/test_wits0_live_view.py",
        "tests/test_wits0_network_preflight.py",
        # Dashboard scenes hit 0xC0000005 after earlier pyqtgraph scenarios in
        # the Windows offscreen shard. Each test still runs in a fresh process.
        "tests/test_wits0_operator_dashboard.py",
    }
)
_SINGLE_TEST_PROCESS_FILES = frozenset(
    {
        "tests/test_main_window.py",
        *_FORCED_NATIVE_BATCH_FILES,
    }
)


def _exit_immediately(result: int) -> None:
    if sys.platform == "win32":
        import ctypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.GetCurrentProcess.restype = ctypes.c_void_p
        kernel32.TerminateProcess.argtypes = (ctypes.c_void_p, ctypes.c_uint)
        kernel32.TerminateProcess.restype = ctypes.c_int
        process = kernel32.GetCurrentProcess()
        if kernel32.TerminateProcess(process, result) == 0:
            raise ctypes.WinError(ctypes.get_last_error())
        raise RuntimeError("TerminateProcess returned before the process stopped")
    os._exit(result)


def _configure_environment() -> None:
    os.environ["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    os.environ.setdefault("QT_OPENGL", "software")
    os.environ.setdefault("QT_QUICK_BACKEND", "software")
    os.environ.setdefault("LIBGL_ALWAYS_SOFTWARE", "1")
    os.environ.setdefault("PYTHONUNBUFFERED", "1")


def _run_single_pytest(args: Sequence[str]) -> int:
    _configure_environment()
    import pytest

    return int(
        pytest.main(
            [
                "-vv",
                "--tb=short",
                "-p",
                "pytest_asyncio.plugin",
                *args,
            ]
        )
    )


def _explicit_test_selection(args: Sequence[str]) -> bool:
    return any(
        not value.startswith("-")
        and (
            "::" in value
            or value.endswith(".py")
            or value.startswith("tests/")
            or value.startswith("tests\\")
        )
        for value in args
    )


def _all_test_files() -> tuple[Path, ...]:
    return tuple(
        sorted(
            (path for path in Path("tests").rglob("test*.py") if path.is_file()),
            key=lambda path: path.as_posix().casefold(),
        )
    )


def _top_level_test_nodes(path: Path) -> tuple[str, ...]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    prefix = path.as_posix()
    local_classes = {
        item.name: item for item in tree.body if isinstance(item, ast.ClassDef)
    }

    def inherits_unittest(
        item: ast.ClassDef, seen: frozenset[str] = frozenset()
    ) -> bool:
        """Follow local TestCase subclasses, including non-Test-named children."""
        if item.name in seen:
            return False
        ancestry = seen | {item.name}
        for base in item.bases:
            if isinstance(base, ast.Attribute) and base.attr == "TestCase":
                return True
            if not isinstance(base, ast.Name):
                continue
            if base.id == "TestCase":
                return True
            parent = local_classes.get(base.id)
            if parent is not None and inherits_unittest(parent, ancestry):
                return True
        return False

    def test_methods(
        item: ast.ClassDef, seen: frozenset[str] = frozenset()
    ) -> tuple[str, ...]:
        """Include inherited local test methods for each collected subclass."""
        if item.name in seen:
            return ()
        ancestry = seen | {item.name}
        names: list[str] = []
        for base in item.bases:
            if isinstance(base, ast.Name):
                parent = local_classes.get(base.id)
                if parent is not None:
                    names.extend(test_methods(parent, ancestry))
        for child in item.body:
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if child.name.startswith("test_"):
                    names.append(child.name)
        return tuple(dict.fromkeys(names))

    nodes: list[str] = []
    for item in tree.body:
        if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if item.name.startswith("test_"):
                nodes.append(f"{prefix}::{item.name}")
            continue
        if not isinstance(item, ast.ClassDef):
            continue
        if not item.name.startswith("Test") and not inherits_unittest(item):
            continue
        for name in test_methods(item):
            nodes.append(f"{prefix}::{item.name}::{name}")
    return tuple(nodes)

def _requires_native_batch(path: Path, nodes: Sequence[str]) -> bool:
    return (
        path.as_posix() in _FORCED_NATIVE_BATCH_FILES
        or len(nodes) >= _NATIVE_HEAVY_TEST_THRESHOLD
    )


def _heavy_test_batches(
    files: Sequence[Path],
) -> tuple[tuple[str, tuple[str, ...]], ...]:
    batches: list[tuple[str, tuple[str, ...]]] = []
    for path in files:
        nodes = _top_level_test_nodes(path)
        if not _requires_native_batch(path, nodes):
            continue
        path_name = path.as_posix()
        if path_name == _WORKSPACE_FOCUS_TEST_PATH:
            from geoworkbench.services.localization import AppLanguage

            language_test = (
                f"{path_name}::test_tablet_workspace_focus_restores_chrome_and_keeps_form_editing"
            )
            nodes = tuple(node for node in nodes if node != language_test) + tuple(
                f"{language_test}[{language.value}]" for language in AppLanguage
            )
        if not nodes:
            # Forced native files can hold pytest-collected cases not visible
            # to the top-level AST test-function finder, such as a unittest
            # TestCase with a non-Test class name or generated tests.
            # Run the module so missing collection fails rather than skipping.
            batches.append((path_name, (path_name,)))
            continue
        batch_size = (
            1 if path_name in _SINGLE_TEST_PROCESS_FILES else _NATIVE_TEST_BATCH_SIZE
        )
        for offset in range(0, len(nodes), batch_size):
            batch = nodes[offset : offset + batch_size]
            batches.append((path_name, batch))
    return tuple(batches)


def _test_file_shards(
    shard_count: int,
    files: Sequence[Path] | None = None,
) -> tuple[tuple[str, ...], ...]:
    selected = tuple(files) if files is not None else _all_test_files()
    regular_files: list[Path] = []
    for path in selected:
        nodes = _top_level_test_nodes(path)
        if not _requires_native_batch(path, nodes):
            regular_files.append(path)
    if not regular_files:
        return ()
    shard_count = max(1, min(shard_count, len(regular_files)))
    total_weight = sum(max(1, path.stat().st_size) for path in regular_files)
    target_weight = max(1, total_weight // shard_count)

    shards: list[list[str]] = [[]]
    current_weight = 0
    for path in regular_files:
        remaining_files = len(regular_files) - sum(len(shard) for shard in shards)
        remaining_shards = shard_count - len(shards)
        weight = max(1, path.stat().st_size)
        should_split = (
            len(shards) < shard_count
            and bool(shards[-1])
            and current_weight >= target_weight
            and remaining_files >= remaining_shards
        )
        if should_split:
            shards.append([])
            current_weight = 0
        shards[-1].append(path.as_posix())
        current_weight += weight

    return tuple(tuple(shard) for shard in shards if shard)


def _run_child(
    args: Sequence[str],
    selectors: Sequence[str],
    environment: dict[str, str],
) -> int:
    try:
        completed = subprocess.run(
            [sys.executable, __file__, _CHILD_FLAG, *args, *selectors],
            env=environment,
            check=False,
            timeout=_CHILD_TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired:
        # subprocess.run has killed and waited for the timed-out child. Its
        # inherited stdout/stderr remain in the quality log; never report a
        # partial test run as success or proceed to later shards.
        print(
            f"Test subprocess timeout: {_CHILD_TIMEOUT_SECONDS}s; "
            f"exit={_CHILD_TIMEOUT_EXIT}; selectors={', '.join(selectors)}",
            file=sys.stderr,
            flush=True,
        )
        return _CHILD_TIMEOUT_EXIT
    result = int(completed.returncode)
    if result:
        # Native Qt failures may exit without a pytest summary. Keep the exact
        # selector and Windows status visible in both console and CI logs.
        print(
            f"Test subprocess failed: exit={result} (0x{result & 0xFFFFFFFF:08X}); "
            f"selectors={', '.join(selectors)}",
            file=sys.stderr,
            flush=True,
        )
    return result


def _run_isolated_shards(args: Sequence[str]) -> int:
    requested = os.environ.get("GEOLOG_TEST_SHARDS", str(_DEFAULT_WINDOWS_SHARDS))
    try:
        shard_count = int(requested)
    except ValueError:
        print(f"Invalid GEOLOG_TEST_SHARDS value: {requested!r}", file=sys.stderr)
        return 2
    if shard_count < 1:
        print("GEOLOG_TEST_SHARDS must be at least 1", file=sys.stderr)
        return 2

    files = _all_test_files()
    shards = _test_file_shards(shard_count, files)
    heavy_batches = _heavy_test_batches(files)
    if not shards and not heavy_batches:
        print("No test files found under tests/", file=sys.stderr)
        return 5

    environment = os.environ.copy()
    _configure_environment()
    environment.update(os.environ)
    for index, selectors in enumerate(shards, start=1):
        print(
            f"\n=== pytest isolated shard {index}/{len(shards)}: "
            f"{len(selectors)} files ===",
            flush=True,
        )
        if result := _run_child(args, selectors, environment):
            return result

    for index, (path, selectors) in enumerate(heavy_batches, start=1):
        print(
            f"\n=== pytest native-heavy batch {index}/{len(heavy_batches)}: "
            f"{path}, {len(selectors)} test functions ===",
            flush=True,
        )
        if result := _run_child(args, selectors, environment):
            return result
    return 0


def main() -> int:
    arguments = [value for value in sys.argv[1:] if value != _CHILD_FLAG]
    if _CHILD_FLAG in sys.argv:
        return _run_single_pytest(arguments)
    if sys.platform == "win32" and not _explicit_test_selection(arguments):
        return _run_isolated_shards(arguments)
    return _run_single_pytest(arguments)


if __name__ == "__main__":
    result = main()
    # PySide/Qt may crash in the host container while the Python interpreter is
    # tearing down native GUI singletons, after pytest has already completed.
    # Exit directly after flushing the verified pytest result; this does not skip
    # tests and prevents an unrelated native shutdown fault from replacing it.
    sys.stdout.flush()
    sys.stderr.flush()
    _exit_immediately(result)
