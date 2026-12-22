"""Manually replay known Windows native Qt crash selectors in fresh/paired processes.

No arbitrary selector or shell command can be provided by workflow inputs.
This tool does not change the mandatory Windows Release Gate.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any


SCENARIOS = (
    (
        "dataset-merge-undo",
        "tests/test_main_window.py::"
        "test_window_global_undo_routes_dataset_merge_and_keeps_local_action_domain_safe",
    ),
    (
        "tablet-rebuild",
        "tests/test_tablet_plot_close_order.py::"
        "test_repeated_tablet_rebuild_releases_detached_plots_before_replacement",
    ),
    (
        "track-x-scale",
        "tests/test_main_window.py::test_window_applies_selected_track_x_scale",
    ),
    (
        "normalized-gas-tablet",
        "tests/test_main_window_normalized_gas_tablet.py::"
        "test_show_normalized_gas_button_opens_tablet_and_adds_track",
    ),
    (
        "lithology-undo",
        "tests/test_main_window.py::test_window_global_undo_routes_lithology_edits",
    ),
    (
        "header-curve-redo",
        "tests/test_main_window.py::"
        "test_window_global_undo_routes_header_and_curve_edits_in_chronological_order",
    ),
    (
        "tabular-export-language-kk-en",
        "tests/test_tabular_export_output_language.py::"
        "test_all_six_outputs_share_language_without_relocalizing_operator_ui[kk-en]",
    ),
    (
        "tabular-export-language-en-ru",
        "tests/test_tabular_export_output_language.py::"
        "test_all_six_outputs_share_language_without_relocalizing_operator_ui[en-ru]",
    ),
    (
        "wits0-capture-reopen",
        "tests/test_wits0_capture_reopen_runtime.py::"
        "test_real_capture_dialog_restores_open_runtime_workspace_and_sequence[.geolog.json-ru]",
    ),
    (
        "gis-profile-stale-well",
        "tests/test_gis_profile_tablet_navigation.py::"
        "test_panel_discards_stale_context[well]",
    ),
)
COMPOSITION_SAMPLE = (
    "tests/test_adaptive_geology_dialogs.py::"
    "test_tablet_filling_composition_loads_exact_sample_and_retains_its_analysis_and_description"
)
COMPOSITION_COLLISION = (
    "tests/test_adaptive_geology_dialogs.py::"
    "test_tablet_filling_new_composition_retries_exact_collision_with_entered_values"
)
WORKSPACE_FOCUS = (
    "tests/test_tablet_workspace_focus.py::"
    "test_tablet_workspace_focus_restores_chrome_and_keeps_form_editing"
)
ARCHIE_STALE_CONTEXT = (
    "tests/test_gis_archie_tablet_handoff.py::"
    "test_transient_archie_panel_discards_stale_source_or_context"
)
CURVE_PICKER_LARGE_CATALOG = (
    "tests/test_main_window_visible_depth_refresh.py::"
    "test_tablet_curve_picker_has_operable_scrollbars_for_large_las_catalog"
)
REPORT_PREVIEW_EDIT = "tests/test_report_preview_move_edit.py::"
DEFAULT_PROFILE = "default"
REPLAY_PROFILES = {
    DEFAULT_PROFILE: SCENARIOS,
    "adaptive-geology": (
        ("composition-legacy-description", f"{COMPOSITION_SAMPLE}[legacy-description-only]"),
        ("composition-preserve-legacy", f"{COMPOSITION_SAMPLE}[preserve-distinct-legacy-texts]"),
        ("composition-edit-russian-lba", f"{COMPOSITION_SAMPLE}[edit-russian-lba-only]"),
        ("composition-edit-occupied-interval", f"{COMPOSITION_COLLISION}[edited-onto-sample]"),
        ("composition-legacy-duplicates", f"{COMPOSITION_COLLISION}[legacy-duplicates]"),
    ),
    "workspace-focus": (
        ("workspace-focus-ru", f"{WORKSPACE_FOCUS}[ru]"),
        ("workspace-focus-kk", f"{WORKSPACE_FOCUS}[kk]"),
        ("workspace-focus-en", f"{WORKSPACE_FOCUS}[en]"),
    ),
    "curve-picker-large-catalog": (
        ("curve-picker-40", f"{CURVE_PICKER_LARGE_CATALOG}[40]"),
        ("curve-picker-120", f"{CURVE_PICKER_LARGE_CATALOG}[120]"),
    ),
    "report-preview-teardown": (
        (
            "preview-drag-export",
            f"{REPORT_PREVIEW_EDIT}test_drag_existing_mark_undo_redo_and_export_with_real_qt_events",
        ),
        (
            "preview-multiline",
            f"{REPORT_PREVIEW_EDIT}test_edit_existing_multiline_text_persists_and_cancel_is_noop",
        ),
        ("preview-stroke", f"{REPORT_PREVIEW_EDIT}test_stroke_midpoint_drag_and_hit_target_removal"),
        (
            "preview-rejected-save",
            f"{REPORT_PREVIEW_EDIT}test_rejected_save_does_not_change_preview_history_or_saved_marks",
        ),
    ),
    "archie-stale-context": (
        ("archie-outside-interval", f"{ARCHIE_STALE_CONTEXT}[outside_interval]"),
        ("archie-axis", f"{ARCHIE_STALE_CONTEXT}[axis]"),
        ("archie-dataset", f"{ARCHIE_STALE_CONTEXT}[dataset]"),
        ("archie-well", f"{ARCHIE_STALE_CONTEXT}[well]"),
        ("archie-layout", f"{ARCHIE_STALE_CONTEXT}[layout]"),
    ),
}
MODES = ("isolated", "sequence", "both")
MAX_REPETITIONS = 4
CHILD_TIMEOUT_SECONDS = 150
# Four repetitions × (ten isolated + one combined) = 44 children.
# Worst-case child timeout budget: 110 of the manual workflow's 145 minutes.
# Windows crash statuses previously observed in mandatory Qt/pyqtgraph CI.
WINDOWS_NATIVE_CRASH_CODES = frozenset({0xC0000005, 0xC0000374})


def replay_plan(
    repetitions: int,
    mode: str,
    *,
    profile: str = DEFAULT_PROFILE,
) -> tuple[tuple[int, str, tuple[str, ...]], ...]:
    """Run confirmed native-crash selectors alone and in one shared process."""

    if not isinstance(repetitions, int) or isinstance(repetitions, bool):
        raise ValueError("repetitions must be an integer")
    if not 1 <= repetitions <= MAX_REPETITIONS:
        raise ValueError(f"repetitions must be between 1 and {MAX_REPETITIONS}")
    if mode not in MODES:
        raise ValueError(f"mode must be one of {MODES}")
    if not isinstance(profile, str) or profile not in REPLAY_PROFILES:
        raise ValueError(f"profile must be one of {tuple(REPLAY_PROFILES)}")

    scenarios = REPLAY_PROFILES[profile]
    plan: list[tuple[int, str, tuple[str, ...]]] = []
    for iteration in range(1, repetitions + 1):
        if mode in ("isolated", "both"):
            for label, selector in scenarios:
                plan.append((iteration, label, (selector,)))
        if mode in ("sequence", "both"):
            plan.append(
                (iteration, "combined", tuple(selector for _, selector in scenarios))
            )
    return tuple(plan)


def _captured_text(value: str | bytes | None) -> str:
    if value is None:
        return ""
    return value.decode("utf-8", errors="replace") if isinstance(value, bytes) else value


def _save_results_atomically(path: Path, report: dict[str, Any]) -> None:
    """Replace the snapshot only after a complete, flushed JSON write.

    An interrupted diagnostic must not truncate the previous valid results.
    The temporary file lives beside its destination for an atomic rename on
    Windows and is removed if writing or replacement fails.
    """

    pending: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=path.parent,
            prefix=".results-",
            suffix=".tmp",
            delete=False,
        ) as handle:
            pending = Path(handle.name)
            json.dump(report, handle, indent=2, ensure_ascii=False)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(pending, path)
    finally:
        if pending is not None:
            pending.unlink(missing_ok=True)


def execute_replay(
    output_dir: Path,
    *,
    repetitions: int,
    mode: str,
    profile: str = DEFAULT_PROFILE,
    runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    python_executable: str = sys.executable,
) -> bool:
    """Collect every result and report failure if any test or child process fails."""

    plan = replay_plan(repetitions, mode, profile=profile)
    output_dir.mkdir(parents=True, exist_ok=True)
    report_path = output_dir / "results.json"
    results: list[dict[str, Any]] = []

    def save_progress() -> None:
        report = {
            "schema_version": 1,
            "profile": profile,
            "mode": mode,
            "repetitions": repetitions,
            "all_passed": len(results) == len(plan) and all(
                item["status"] == "passed" for item in results
            ),
            "completed": len(results),
            "expected": len(plan),
            "results": results,
        }
        _save_results_atomically(report_path, report)

    # Preserve an explicitly incomplete record even if the first child never returns.
    save_progress()

    for iteration, label, selectors in plan:
        log_name = f"iteration-{iteration:02d}-{label}.txt"
        command = (
            python_executable,
            "scripts/run_tests.py",
            "-p",
            "no:cacheprovider",
            *selectors,
        )
        returncode: int | None
        timed_out = False
        launch_error = False
        try:
            completed = runner(
                command,
                text=True,
                encoding="utf-8",
                errors="replace",
                capture_output=True,
                timeout=CHILD_TIMEOUT_SECONDS,
                check=False,
            )
            returncode = int(completed.returncode)
            output = _captured_text(completed.stdout) + _captured_text(completed.stderr)
        except subprocess.TimeoutExpired as exc:
            returncode = None
            timed_out = True
            output = _captured_text(exc.stdout) + _captured_text(exc.stderr)
            output += f"\nChild exceeded {CHILD_TIMEOUT_SECONDS} seconds\n"
        except OSError as exc:
            returncode = None
            launch_error = True
            output = f"Replay child launch failed: {type(exc).__name__}: {exc}\n"

        (output_dir / log_name).write_text(output, encoding="utf-8")
        if launch_error:
            status = "launch_error"
        elif timed_out:
            status = "timeout"
        elif returncode == 0:
            status = "passed"
        elif (
            returncode is not None
            and (returncode & 0xFFFFFFFF) in WINDOWS_NATIVE_CRASH_CODES
        ):
            status = "native_crash"
        else:
            status = "failed"
        result = {
            "iteration": iteration,
            "scenario": label,
            "selectors": list(selectors),
            "status": status,
            "exit_code": returncode,
            "windows_exit_hex": (
                f"0x{returncode & 0xFFFFFFFF:08X}" if returncode is not None else None
            ),
            "log_file": log_name,
        }
        results.append(result)
        # Keep the last complete snapshot intact across interrupted writes.
        save_progress()
        print(
            f"Qt replay {iteration}/{repetitions} {label}: {result['status']} "
            f"({result['windows_exit_hex'] or 'no-exit-code'})",
            flush=True,
        )
    return all(item["status"] == "passed" for item in results)


def main() -> int:
    parser = argparse.ArgumentParser(description="Replay known Qt #544 Windows selectors")
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--repetitions", type=int, default=2)
    parser.add_argument("--mode", choices=MODES, default="both")
    parser.add_argument("--profile", choices=tuple(REPLAY_PROFILES), default=DEFAULT_PROFILE)
    args = parser.parse_args()
    try:
        success = execute_replay(
            args.output_dir, repetitions=args.repetitions, mode=args.mode, profile=args.profile
        )
    except ValueError as exc:
        parser.error(str(exc))
    return 0 if success else 1


if __name__ == "__main__":
    raise SystemExit(main())
