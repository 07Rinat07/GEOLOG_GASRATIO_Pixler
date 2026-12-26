from __future__ import annotations

import json
import subprocess

import pytest

import tools.replay_windows_qt_native as replay_module
from tools.replay_windows_qt_native import (
    CHILD_TIMEOUT_SECONDS,
    MAX_REPETITIONS,
    SCENARIOS,
    execute_replay,
    replay_plan,
)


ADAPTIVE_PROFILE = "adaptive-geology"
_COMPOSITION = (
    "tests/test_adaptive_geology_dialogs.py::"
    "test_tablet_filling_composition_loads_exact_sample_and_retains_its_analysis_and_description"
)
_COLLISION = (
    "tests/test_adaptive_geology_dialogs.py::"
    "test_tablet_filling_new_composition_retries_exact_collision_with_entered_values"
)
ADAPTIVE_SELECTORS = (
    f"{_COMPOSITION}[legacy-description-only]",
    f"{_COMPOSITION}[preserve-distinct-legacy-texts]",
    f"{_COMPOSITION}[edit-russian-lba-only]",
    f"{_COLLISION}[edited-onto-sample]",
    f"{_COLLISION}[legacy-duplicates]",
)


def test_replay_plan_is_bounded_and_only_uses_known_selectors() -> None:
    plan = replay_plan(2, "both")
    assert len(plan) == 22
    assert [part[1] for part in plan] == [
        "dataset-merge-undo",
        "tablet-rebuild",
        "track-x-scale",
        "normalized-gas-tablet",
        "lithology-undo",
        "header-curve-redo",
        "tabular-export-language-kk-en",
        "tabular-export-language-en-ru",
        "wits0-capture-reopen",
        "gis-profile-stale-well",
        "combined",
    ] * 2
    for i, (_, selector) in enumerate(SCENARIOS):
        assert plan[i][2] == (selector,)
    assert plan[10][2] == tuple(selector for _, selector in SCENARIOS)


def test_adaptive_geology_replays_exact_cases_alone_and_in_observed_order() -> None:
    assert replay_module.DEFAULT_PROFILE == "default"
    assert set(replay_module.REPLAY_PROFILES) == {
        "default", ADAPTIVE_PROFILE, "workspace-focus", "archie-stale-context",
        "curve-picker-large-catalog", "report-preview-teardown",
    }
    assert replay_plan(1, "both", profile="default") == replay_plan(1, "both")

    plan = replay_plan(1, "both", profile=ADAPTIVE_PROFILE)
    assert len(plan) == len(ADAPTIVE_SELECTORS) + 1
    assert len({label for _, label, _ in plan}) == len(plan)
    assert tuple(selectors for _, _, selectors in plan[:-1]) == tuple(
        (selector,) for selector in ADAPTIVE_SELECTORS
    )
    assert plan[-1] == (1, "combined", ADAPTIVE_SELECTORS)
    assert replay_plan(1, "isolated", profile=ADAPTIVE_PROFILE) == plan[:-1]
    assert replay_plan(1, "sequence", profile=ADAPTIVE_PROFILE) == plan[-1:]


def test_workspace_focus_replays_language_cases_in_order_and_preserves_crash(tmp_path) -> None:
    base = ("tests/test_tablet_workspace_focus.py::"
            "test_tablet_workspace_focus_restores_chrome_and_keeps_form_editing")
    selectors = tuple(f"{base}[{language}]" for language in ("ru", "kk", "en"))
    plan = replay_plan(1, "both", profile="workspace-focus")
    assert plan == (
        (1, "workspace-focus-ru", (selectors[0],)),
        (1, "workspace-focus-kk", (selectors[1],)),
        (1, "workspace-focus-en", (selectors[2],)),
        (1, "combined", selectors),
    )
    assert replay_plan(1, "isolated", profile="workspace-focus") == plan[:-1]
    assert replay_plan(1, "sequence", profile="workspace-focus") == plan[-1:]
    commands = []

    def run(command, **kwargs):
        commands.append(command[4:])
        return subprocess.CompletedProcess(
            command, 0xC0000005 if len(commands) == 4 else 0, stdout="child", stderr=""
        )

    assert not execute_replay(tmp_path, repetitions=1, mode="both",
                              profile="workspace-focus", runner=run)
    assert commands == [(selector,) for selector in selectors] + [selectors]
    report = json.loads((tmp_path / "results.json").read_text(encoding="utf-8"))
    assert report["profile"] == "workspace-focus"
    assert report["completed"] == report["expected"] == 4
    assert report["all_passed"] is False
    assert [item["status"] for item in report["results"]] == ["passed"] * 3 + ["native_crash"]
    assert report["results"][-1]["windows_exit_hex"] == "0xC0000005"


@pytest.mark.parametrize("profile", ["unlisted", "", None, {"adaptive-geology": []}])
def test_replay_plan_rejects_caller_supplied_profiles(profile) -> None:
    with pytest.raises(ValueError, match="profile"):
        replay_plan(1, "both", profile=profile)


@pytest.mark.parametrize("repetitions", [0, -1, 5, 6, True, "2"])
def test_replay_plan_rejects_invalid_repetition_counts(repetitions) -> None:
    with pytest.raises(ValueError, match="repetitions"):
        replay_plan(repetitions, "isolated")


def test_track_x_scale_crash_selector_is_replayed_alone_and_in_sequence() -> None:
    selector = "tests/test_main_window.py::test_window_applies_selected_track_x_scale"
    assert SCENARIOS[2] == ("track-x-scale", selector)
    plan = replay_plan(1, "both")
    assert plan[2] == (1, "track-x-scale", (selector,))
    assert selector in plan[10][2]


def test_normalized_gas_tablet_crash_selector_is_replayed_alone_and_in_sequence() -> None:
    selector = (
        "tests/test_main_window_normalized_gas_tablet.py::"
        "test_show_normalized_gas_button_opens_tablet_and_adds_track"
    )
    assert SCENARIOS[3] == ("normalized-gas-tablet", selector)
    plan = replay_plan(1, "both")
    assert plan[3] == (1, "normalized-gas-tablet", (selector,))
    assert selector in plan[10][2]


def test_lithology_undo_native_crash_selector_is_replayed_alone_and_in_sequence() -> None:
    selector = "tests/test_main_window.py::test_window_global_undo_routes_lithology_edits"
    assert SCENARIOS[4] == ("lithology-undo", selector)
    plan = replay_plan(1, "both")
    assert plan[4] == (1, "lithology-undo", (selector,))
    assert selector in plan[10][2]


def test_header_redo_native_crash_replayed_alone_and_in_sequence() -> None:
    selector = (
        "tests/test_main_window.py::"
        "test_window_global_undo_routes_header_and_curve_edits_in_chronological_order"
    )
    assert SCENARIOS[5] == ("header-curve-redo", selector)
    plan = replay_plan(1, "both")
    assert plan[5] == (1, "header-curve-redo", (selector,))
    assert selector in plan[10][2]


def test_tabular_export_kk_en_native_crash_replayed_alone_and_in_sequence() -> None:
    # Release gate #41060885342 attempt 2 crashed in this exact parameter.
    selector = (
        "tests/test_tabular_export_output_language.py::"
        "test_all_six_outputs_share_language_without_relocalizing_operator_ui[kk-en]"
    )
    assert SCENARIOS[6] == ("tabular-export-language-kk-en", selector)
    plan = replay_plan(1, "both")
    assert plan[6] == (1, "tabular-export-language-kk-en", (selector,))
    assert plan[10][2][-4] == selector
    assert len(set(plan[10][2])) == len(SCENARIOS)


def test_new_en_ru_native_crash_replayed_alone_and_in_sequence() -> None:
    # Post-merge main Release Gate #41568388158, exact failing parameter.
    selector = (
        "tests/test_tabular_export_output_language.py::"
        "test_all_six_outputs_share_language_without_relocalizing_operator_ui[en-ru]"
    )
    assert SCENARIOS[7] == ("tabular-export-language-en-ru", selector)
    plan = replay_plan(1, "both")
    assert plan[7] == (1, "tabular-export-language-en-ru", (selector,))
    assert plan[10][2][-3] == selector
    assert len(set(plan[10][2])) == len(SCENARIOS)


def test_wits0_reopen_crash_selector_replayed_alone_and_in_sequence() -> None:
    selector = (
        "tests/test_wits0_capture_reopen_runtime.py::"
        "test_real_capture_dialog_restores_open_runtime_workspace_and_sequence[.geolog.json-ru]"
    )
    assert SCENARIOS[8] == ("wits0-capture-reopen", selector)
    plan = replay_plan(1, "both")
    assert plan[8] == (1, "wits0-capture-reopen", (selector,))
    assert plan[10][2][-2] == selector
    assert len(set(plan[10][2])) == len(SCENARIOS)



def test_gis_profile_stale_well_native_crash_replayed_alone_and_in_sequence() -> None:
    # Release Gate #44454305332: 0xC0000005 in pyqtgraph ViewBoxMenu initialization.
    selector = (
        "tests/test_gis_profile_tablet_navigation.py::"
        "test_panel_discards_stale_context[well]"
    )
    assert SCENARIOS[9] == ("gis-profile-stale-well", selector)
    plan = replay_plan(1, "both")
    assert plan[9] == (1, "gis-profile-stale-well", (selector,))
    assert plan[10][2][-1] == selector
    assert len(set(plan[10][2])) == len(SCENARIOS)

def test_maximum_replay_budget_reserves_time_for_windows_setup_and_artifacts() -> None:
    plan = replay_plan(MAX_REPETITIONS, "both")
    assert len(plan) == 44
    assert len(plan) * CHILD_TIMEOUT_SECONDS <= 110 * 60
    assert plan[-1][1] == "combined"


def test_adaptive_replay_keeps_profile_in_progress_and_crash_evidence(tmp_path) -> None:
    commands = []

    def run(command, **kwargs):
        snapshot = json.loads((tmp_path / "results.json").read_text(encoding="utf-8"))
        assert snapshot["profile"] == ADAPTIVE_PROFILE
        assert snapshot["completed"] == len(commands)
        assert snapshot["all_passed"] is False
        assert kwargs["timeout"] == CHILD_TIMEOUT_SECONDS
        commands.append(command[4:])
        return subprocess.CompletedProcess(
            command, -1073741819 if len(commands) == 6 else 0, stdout="child", stderr=""
        )

    assert not execute_replay(
        tmp_path, repetitions=1, mode="both", profile=ADAPTIVE_PROFILE, runner=run
    )
    assert commands == [(selector,) for selector in ADAPTIVE_SELECTORS] + [ADAPTIVE_SELECTORS]
    report = json.loads((tmp_path / "results.json").read_text(encoding="utf-8"))
    assert report["profile"] == ADAPTIVE_PROFILE
    assert report["completed"] == report["expected"] == 6
    assert report["all_passed"] is False
    assert [child["status"] for child in report["results"]] == ["passed"] * 5 + ["native_crash"]
    assert report["results"][-1]["windows_exit_hex"] == "0xC0000005"


def test_cli_passes_explicit_profile_to_replay(tmp_path, monkeypatch) -> None:
    def execute(output_dir, *, repetitions, mode, profile):
        assert output_dir == tmp_path
        assert repetitions == 1
        assert mode == "sequence"
        assert profile == ADAPTIVE_PROFILE
        return True

    monkeypatch.setattr(replay_module, "execute_replay", execute)
    monkeypatch.setattr(replay_module.sys, "argv", [
        "replay_windows_qt_native.py", "--output-dir", str(tmp_path),
        "--repetitions", "1", "--mode", "sequence", "--profile", ADAPTIVE_PROFILE,
    ])
    assert replay_module.main() == 0


def test_replay_plan_rejects_arbitrary_scenarios() -> None:
    with pytest.raises(ValueError, match="mode"):
        replay_plan(1, "external-command")


def test_replay_collects_all_child_failures_without_masking_windows_crash(tmp_path) -> None:
    commands = []
    def run(command, **kwargs):
        commands.append((command, kwargs))
        status = 3221225477 if len(commands) == 2 else 0
        return subprocess.CompletedProcess(command, status, stdout="synthetic run\n", stderr="")

    success = execute_replay(
        tmp_path / "diagnostics",
        repetitions=1,
        mode="both",
        runner=run,
        python_executable="python.exe",
    )

    assert success is False
    assert len(commands) == 11
    assert commands[0][0][:4] == (
        "python.exe",
        "scripts/run_tests.py",
        "-p",
        "no:cacheprovider",
    )
    assert commands[10][0][-10:] == tuple(selector for _, selector in SCENARIOS)
    assert all(call[1]["timeout"] == CHILD_TIMEOUT_SECONDS for call in commands)
    assert all(call[1]["check"] is False for call in commands)
    report = json.loads((tmp_path / "diagnostics" / "results.json").read_text("utf-8"))
    assert report["completed"] == report["expected"] == 11
    assert report["all_passed"] is False
    assert [item["status"] for item in report["results"]] == [
        "passed",
        "native_crash",
        "passed",
        "passed",
        "passed",
        "passed",
        "passed",
        "passed",
        "passed",
        "passed",
        "passed",
    ]
    assert report["results"][1]["windows_exit_hex"] == "0xC0000005"
    assert (tmp_path / "diagnostics" / "iteration-01-tablet-rebuild.txt").exists()


@pytest.mark.parametrize(
    ("exit_code", "expected_status", "expected_hex"),
    [
        (0xC0000005, "native_crash", "0xC0000005"),
        (-1073741819, "native_crash", "0xC0000005"),
        (0xC0000374, "native_crash", "0xC0000374"),
        (1, "failed", "0x00000001"),
        (5, "failed", "0x00000005"),
    ],
)
def test_replay_classifies_known_windows_native_codes_without_masking_failures(
    tmp_path, exit_code, expected_status, expected_hex
) -> None:
    def run(command, **kwargs):
        return subprocess.CompletedProcess(
            command, exit_code, stdout="synthetic child", stderr=""
        )

    assert not execute_replay(
        tmp_path, repetitions=1, mode="sequence", runner=run
    )
    report = json.loads((tmp_path / "results.json").read_text(encoding="utf-8"))
    assert report["completed"] == report["expected"] == 1
    assert report["all_passed"] is False
    result = report["results"][0]
    assert result["status"] == expected_status
    assert result["exit_code"] == exit_code
    assert result["windows_exit_hex"] == expected_hex
    assert (tmp_path / result["log_file"]).read_text(
        encoding="utf-8"
    ) == "synthetic child"


def test_replay_timeout_is_reported_as_failure_and_other_runs_continue(tmp_path) -> None:
    calls = []
    def run(command, **kwargs):
        calls.append(command)
        if len(calls) == 1:
            raise subprocess.TimeoutExpired(command, CHILD_TIMEOUT_SECONDS, output=b"partial output")
        return subprocess.CompletedProcess(command, 0, stdout="passed", stderr="")

    assert not execute_replay(
        tmp_path, repetitions=1, mode="isolated", runner=run
    )
    report = json.loads((tmp_path / "results.json").read_text("utf-8"))
    assert len(calls) == 10
    assert report["results"][0]["status"] == "timeout"
    assert report["results"][0]["exit_code"] is None
    assert report["results"][1]["status"] == "passed"
    assert report["results"][2]["status"] == "passed"
    assert "partial output" in (tmp_path / "iteration-01-dataset-merge-undo.txt").read_text(
        "utf-8"
    )


def test_replay_child_launch_error_is_recorded_without_masking_other_results(
    tmp_path,
) -> None:
    calls = []

    def run(command, **kwargs):
        calls.append(command)
        if len(calls) == 1:
            raise FileNotFoundError("synthetic missing Python executable")
        return subprocess.CompletedProcess(command, 0, stdout="passed", stderr="")

    assert not execute_replay(
        tmp_path,
        repetitions=1,
        mode="isolated",
        runner=run,
    )
    report = json.loads((tmp_path / "results.json").read_text(encoding="utf-8"))
    assert len(calls) == 10
    assert report["completed"] == report["expected"] == 10
    assert report["all_passed"] is False
    assert [item["status"] for item in report["results"]] == [
        "launch_error",
        "passed",
        "passed",
        "passed",
        "passed",
        "passed",
        "passed",
        "passed",
        "passed",
        "passed",
    ]
    first = report["results"][0]
    assert first["exit_code"] is None
    assert first["windows_exit_hex"] is None
    assert "FileNotFoundError" in (
        tmp_path / first["log_file"]
    ).read_text(encoding="utf-8")
    assert "synthetic missing Python executable" in (
        tmp_path / first["log_file"]
    ).read_text(encoding="utf-8")
    assert report["results"][1]["exit_code"] == 0


def test_replay_success_returns_success_and_summary(tmp_path) -> None:
    def run(command, **kwargs):
        return subprocess.CompletedProcess(command, 0, stdout="", stderr="")

    assert execute_replay(tmp_path, repetitions=1, mode="sequence", runner=run)
    report = json.loads((tmp_path / "results.json").read_text("utf-8"))
    assert report["profile"] == "default"
    assert report["all_passed"] is True
    assert report["completed"] == report["expected"] == 1



def test_partial_replay_never_reports_success_while_children_remain(tmp_path) -> None:
    snapshots: list[dict] = []

    def run(command, **kwargs):
        path = tmp_path / "results.json"
        if path.exists():
            snapshots.append(json.loads(path.read_text(encoding="utf-8")))
        return subprocess.CompletedProcess(command, 0, stdout="passed", stderr="")

    assert execute_replay(tmp_path, repetitions=1, mode="both", runner=run)
    assert len(snapshots) == 11
    assert [report["completed"] for report in snapshots] == list(range(11))
    assert all(report["expected"] == 11 for report in snapshots)
    assert all(report["all_passed"] is False for report in snapshots)
    final = json.loads((tmp_path / "results.json").read_text(encoding="utf-8"))
    assert final["completed"] == final["expected"] == 11
    assert final["all_passed"] is True


def test_interruption_before_first_child_result_keeps_initial_failure_snapshot(tmp_path) -> None:
    calls = 0

    def interrupt(command, **kwargs):
        nonlocal calls
        calls += 1
        snapshot = json.loads((tmp_path / "results.json").read_text("utf-8"))
        assert snapshot["schema_version"] == 1
        assert snapshot["mode"] == "both"
        assert snapshot["repetitions"] == 1
        assert snapshot["completed"] == 0
        assert snapshot["expected"] == 11
        assert snapshot["results"] == []
        assert snapshot["all_passed"] is False
        raise RuntimeError("synthetic parent interruption before first result")

    with pytest.raises(RuntimeError, match="before first result"):
        execute_replay(tmp_path, repetitions=1, mode="both", runner=interrupt)

    assert calls == 1
    assert not list(tmp_path.glob("iteration-*.txt"))
    saved = json.loads((tmp_path / "results.json").read_text("utf-8"))
    assert saved["completed"] == 0
    assert saved["all_passed"] is False


def test_interrupted_replay_keeps_partial_report_failed(tmp_path) -> None:
    calls = 0

    def run(command, **kwargs):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise RuntimeError("synthetic runner interruption")
        return subprocess.CompletedProcess(command, 0, stdout="passed", stderr="")

    with pytest.raises(RuntimeError, match="synthetic runner interruption"):
        execute_replay(tmp_path, repetitions=1, mode="both", runner=run)
    report = json.loads((tmp_path / "results.json").read_text(encoding="utf-8"))
    assert report["completed"] == 1
    assert report["expected"] == 11
    assert report["all_passed"] is False


def test_atomic_results_snapshot_replaces_complete_json(tmp_path) -> None:
    report_path = tmp_path / "results.json"
    report_path.write_text('{"previous": true}\n', encoding="utf-8")

    replay_module._save_results_atomically(
        report_path, {"completed": 2, "expected": 3, "all_passed": False}
    )

    assert json.loads(report_path.read_text(encoding="utf-8")) == {
        "completed": 2,
        "expected": 3,
        "all_passed": False,
    }
    assert list(tmp_path.glob(".results-*.tmp")) == []


def test_atomic_result_replace_failure_preserves_last_complete_snapshot(
    tmp_path, monkeypatch
) -> None:
    report_path = tmp_path / "results.json"
    previous = '{"completed": 1, "expected": 3, "all_passed": false}\n'
    report_path.write_text(previous, encoding="utf-8")

    def reject_replace(source, destination) -> None:
        assert destination == report_path
        assert source != report_path
        assert report_path.read_text(encoding="utf-8") == previous
        raise OSError("synthetic Windows file replace failure")

    monkeypatch.setattr(replay_module.os, "replace", reject_replace)
    with pytest.raises(OSError, match="synthetic Windows file replace failure"):
        replay_module._save_results_atomically(
            report_path, {"completed": 2, "expected": 3, "all_passed": False}
        )

    assert report_path.read_text(encoding="utf-8") == previous
    assert list(tmp_path.glob(".results-*.tmp")) == []


def test_archie_stale_context_replays_all_five_cases_and_preserves_native_crash(tmp_path):
    # Main run 46827826789: outside_interval and axis passed before dataset crashed.
    base = (
        "tests/test_gis_archie_tablet_handoff.py::"
        "test_transient_archie_panel_discards_stale_source_or_context"
    )
    selectors = tuple(f"{base}[{case}]" for case in (
        "outside_interval", "axis", "dataset", "well", "layout",
    ))
    profile = "archie-stale-context"
    plan = replay_plan(1, "both", profile=profile)
    assert tuple(item[2] for item in plan[:-1]) == tuple((selector,) for selector in selectors)
    assert plan[-1] == (1, "combined", selectors)
    assert replay_plan(1, "isolated", profile=profile) == plan[:-1]
    assert replay_plan(1, "sequence", profile=profile) == plan[-1:]
    commands = []

    def run(command, **kwargs):
        commands.append(command[4:])
        return subprocess.CompletedProcess(
            command, 0xC0000005 if len(commands) == 6 else 0, stdout="child", stderr=""
        )

    assert not execute_replay(tmp_path, repetitions=1, mode="both", profile=profile, runner=run)
    assert commands == [(selector,) for selector in selectors] + [selectors]
    report = json.loads((tmp_path / "results.json").read_text(encoding="utf-8"))
    assert report["profile"] == profile
    assert report["completed"] == report["expected"] == 6
    assert report["all_passed"] is False
    assert [item["status"] for item in report["results"]] == ["passed"] * 5 + ["native_crash"]
    assert report["results"][-1]["windows_exit_hex"] == "0xC0000005"


def test_curve_picker_replays_observed_parameters_in_order_and_preserves_native_failure(tmp_path):
    # Release Gate 49486895492: [40] passed, then [120] crashed in PlotItem.
    base = (
        "tests/test_main_window_visible_depth_refresh.py::"
        "test_tablet_curve_picker_has_operable_scrollbars_for_large_las_catalog"
    )
    selectors = tuple(f"{base}[{count}]" for count in (40, 120))
    profile = "curve-picker-large-catalog"
    plan = replay_plan(1, "both", profile=profile)
    assert plan == (
        (1, "curve-picker-40", (selectors[0],)),
        (1, "curve-picker-120", (selectors[1],)),
        (1, "combined", selectors),
    )
    assert replay_plan(1, "isolated", profile=profile) == plan[:-1]
    assert replay_plan(1, "sequence", profile=profile) == plan[-1:]
    assert len(replay_plan(MAX_REPETITIONS, "both", profile=profile)) == 12
    commands = []

    def run(command, **kwargs):
        commands.append(command[4:])
        return subprocess.CompletedProcess(
            command, 0xC0000005 if len(commands) == 3 else 0,
            stdout="synthetic child", stderr="",
        )

    assert not execute_replay(
        tmp_path, repetitions=1, mode="both", profile=profile, runner=run,
    )
    assert commands == [(selector,) for selector in selectors] + [selectors]
    report = json.loads((tmp_path / "results.json").read_text(encoding="utf-8"))
    assert report["profile"] == profile
    assert report["completed"] == report["expected"] == 3
    assert report["all_passed"] is False
    assert [child["status"] for child in report["results"]] == [
        "passed", "passed", "native_crash",
    ]
    assert report["results"][-1]["windows_exit_hex"] == "0xC0000005"



def test_report_preview_teardown_replays_the_observed_order(tmp_path):
    # PR 1051, Release Gate 50767328863: native crash during Qt fixture teardown.
    base = "tests/test_report_preview_move_edit.py::"
    selectors = tuple(
        base + name
        for name in (
            "test_drag_existing_mark_undo_redo_and_export_with_real_qt_events",
            "test_edit_existing_multiline_text_persists_and_cancel_is_noop",
            "test_stroke_midpoint_drag_and_hit_target_removal",
            "test_rejected_save_does_not_change_preview_history_or_saved_marks",
        )
    )
    profile = "report-preview-teardown"
    plan = replay_plan(1, "both", profile=profile)
    assert tuple(item[2] for item in plan[:-1]) == tuple((selector,) for selector in selectors)
    assert plan[-1] == (1, "combined", selectors)
    assert replay_plan(1, "isolated", profile=profile) == plan[:-1]
    assert replay_plan(1, "sequence", profile=profile) == plan[-1:]
    assert len(replay_plan(MAX_REPETITIONS, "both", profile=profile)) == 20

    def run(command, **kwargs):
        exit_code = 0xC0000005 if tuple(command[4:]) == selectors else 0
        return subprocess.CompletedProcess(command, exit_code, stdout="child", stderr="")

    assert not execute_replay(tmp_path, repetitions=1, mode="both", profile=profile, runner=run)
    report = json.loads((tmp_path / "results.json").read_text(encoding="utf-8"))
    assert report["completed"] == report["expected"] == 5
    assert report["all_passed"] is False
    assert [item["status"] for item in report["results"]] == ["passed"] * 4 + ["native_crash"]
    assert report["results"][-1]["windows_exit_hex"] == "0xC0000005"
