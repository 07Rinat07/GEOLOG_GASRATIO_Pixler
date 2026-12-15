"""Headless checks of native Qt replay artifact identity and completeness."""
from __future__ import annotations

import json

import pytest

from tools import check_qt_replay_evidence
from tools.capture_windows_native_runtime import NATIVE_PACKAGES
from tools.replay_windows_qt_native import replay_plan


SHA = "a" * 40


@pytest.mark.parametrize("filename", ["native-runtime.json", "results.json"])
@pytest.mark.parametrize("number", ["1e400", "-1e400", "1.8e308"])
def test_overflowing_json_number_cannot_certify_evidence(tmp_path, capsys, filename, number):
    _write_artifacts(tmp_path)
    path = tmp_path / filename
    original = path.read_text(encoding="utf-8")
    path.write_text(original[:-1] + ', "extra": [{"number": ' + number + "}]}", encoding="utf-8")
    before = {item.name: item.read_bytes() for item in tmp_path.iterdir()}
    with pytest.raises(ValueError, match="Non-finite JSON evidence number"):
        check_qt_replay_evidence.verify_replay_evidence(tmp_path, SHA)
    assert check_qt_replay_evidence.main([
        "--artifact-dir", str(tmp_path), "--commit", SHA,
    ]) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "Non-finite JSON evidence number" in captured.err
    assert {item.name: item.read_bytes() for item in tmp_path.iterdir()} == before


@pytest.mark.parametrize("filename", ["native-runtime.json", "results.json"])
def test_finite_json_exponents_remain_valid(tmp_path, filename):
    _write_artifacts(tmp_path)
    path = tmp_path / filename
    original = path.read_text(encoding="utf-8")
    path.write_text(original[:-1] + ', "extra": [1.7976931348623157e308, -1e308, 1e-300, 0.0]}',
                    encoding="utf-8")
    before = path.read_bytes()
    report, code = check_qt_replay_evidence.verify_replay_evidence(tmp_path, SHA)
    assert code == 0
    assert report["diagnostic_status"] == "passed"
    assert path.read_bytes() == before


def _write_artifacts(
    tmp_path, *, mode="sequence", repetitions=1, statuses=None, sha=SHA, profile=None
):
    plan = replay_plan(repetitions, mode) if profile is None else replay_plan(
        repetitions, mode, profile=profile
    )
    if statuses is None:
        statuses = ["passed"] * len(plan)
    records = []
    for iteration, label, selectors in plan[:len(statuses)]:
        status = statuses[len(records)]
        code = 0 if status == "passed" else 0xC0000005 if status == "native_crash" else None
        filename = f"iteration-{iteration:02d}-{label}.txt"
        (tmp_path / filename).write_text("synthetic test log", encoding="utf-8")
        records.append({
            "iteration": iteration, "scenario": label, "selectors": list(selectors),
            "status": status, "exit_code": code,
            "windows_exit_hex": f"0x{code & 0xFFFFFFFF:08X}" if code is not None else None,
            "log_file": filename,
        })
    full = len(records) == len(plan)
    report = {
        "schema_version": 1, "mode": mode, "repetitions": repetitions,
        "completed": len(records), "expected": len(plan),
        "all_passed": full and all(s == "passed" for s in statuses),
        "results": records,
    }
    if profile is not None:
        report["profile"] = profile
    (tmp_path / "results.json").write_text(json.dumps(report), encoding="utf-8")
    (tmp_path / "native-runtime.json").write_text(json.dumps({
        "schema_version": 2, "source_commit": sha, "os": "Windows",
        "qt_runtime_version": "6.8.0",
        "python_version": "3.11.9",
        "os_release": "2022Server",
        "machine": "AMD64",
        "qt_test_platform": "offscreen",
        "packages": {name: "1.0" for name in NATIVE_PACKAGES},
    }), encoding="utf-8")
    return plan


def test_complete_green_is_diagnostic_not_proof_of_fix(tmp_path):
    _write_artifacts(tmp_path)
    report, code = check_qt_replay_evidence.verify_replay_evidence(tmp_path, SHA)
    assert code == 0
    assert report["profile"] == "default"
    assert report["diagnostic_status"] == "passed"
    assert report["qt_issue_544_resolved"] is False
    assert report["root_cause_confirmed"] is False


def test_native_crash_is_preserved_as_failure(tmp_path):
    _write_artifacts(tmp_path, statuses=["native_crash"])
    report, code = check_qt_replay_evidence.verify_replay_evidence(tmp_path, SHA)
    assert code == 1
    assert report["native_crash_scenarios"] == ["combined"]
    assert report["failed_children"] == 1


def test_adaptive_geology_profile_preserves_native_failure_in_shared_child(tmp_path):
    profile = "adaptive-geology"
    _write_artifacts(tmp_path, mode="both", statuses=["passed"] * 5 + ["native_crash"], profile=profile)
    report, code = check_qt_replay_evidence.verify_replay_evidence(tmp_path, SHA)
    assert code == 1
    assert report["source_commit"] == SHA
    assert report["profile"] == profile
    assert report["completed"] == report["expected"] == 6
    assert report["native_crash_scenarios"] == ["combined"]
    assert report["root_cause_confirmed"] is False
    assert report["qt_issue_544_resolved"] is False


@pytest.mark.parametrize("profile", ["unlisted", None, {"adaptive-geology": []}])
def test_evidence_cannot_supply_its_own_profile(tmp_path, capsys, profile):
    _write_artifacts(tmp_path)
    path = tmp_path / "results.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["profile"] = profile
    path.write_text(json.dumps(data), encoding="utf-8")

    with pytest.raises(ValueError, match="profile"):
        check_qt_replay_evidence.verify_replay_evidence(tmp_path, SHA)
    assert check_qt_replay_evidence.main([
        "--artifact-dir", str(tmp_path), "--commit", SHA,
    ]) == 2
    assert capsys.readouterr().out == ""


@pytest.mark.parametrize("tampering", ["other-profile", "reordered-selectors"])
def test_adaptive_evidence_rejects_profile_selector_inconsistency(tmp_path, tampering):
    _write_artifacts(tmp_path, profile="adaptive-geology")
    path = tmp_path / "results.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    if tampering == "other-profile":
        data["profile"] = "default"
    else:
        data["results"][0]["selectors"].reverse()
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="trusted plan"):
        check_qt_replay_evidence.verify_replay_evidence(tmp_path, SHA)


def test_incomplete_progress_is_never_success(tmp_path):
    _write_artifacts(tmp_path, mode="both", statuses=["passed"])
    report, code = check_qt_replay_evidence.verify_replay_evidence(tmp_path, SHA)
    assert code == 2
    assert report["diagnostic_status"] == "incomplete"
    assert report["completed"] == 1
    assert report["expected"] == len(replay_plan(1, "both"))


@pytest.mark.parametrize(
    ("option", "value", "message"),
    [
        ("--expected-profile", "adaptive-geology", "expected profile"),
        ("--expected-mode", "sequence", "expected mode"),
        ("--expected-repetitions", "1", "expected repetitions"),
    ],
)
def test_valid_but_wrong_replay_settings_cannot_certify_requested_run(
    tmp_path, capsys, option, value, message,
):
    _write_artifacts(tmp_path, profile="workspace-focus", mode="both", repetitions=2)
    before = {item.name: item.read_bytes() for item in tmp_path.iterdir()}
    assert check_qt_replay_evidence.main([
        "--artifact-dir", str(tmp_path), "--commit", SHA, option, value,
    ]) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert message in captured.err
    assert {item.name: item.read_bytes() for item in tmp_path.iterdir()} == before


@pytest.mark.parametrize("crash", [False, True])
def test_matching_workspace_focus_settings_preserve_diagnostic_outcome(tmp_path, capsys, crash):
    _write_artifacts(tmp_path, profile="workspace-focus", mode="both", repetitions=1,
                     statuses=["passed"] * 3 + ["native_crash" if crash else "passed"])
    assert check_qt_replay_evidence.main([
        "--artifact-dir", str(tmp_path), "--commit", SHA,
        "--expected-profile", "workspace-focus", "--expected-mode", "both",
        "--expected-repetitions", "1",
    ]) == int(crash)
    report = json.loads(capsys.readouterr().out)
    assert report["profile"] == "workspace-focus"
    assert report["completed"] == report["expected"] == 4
    assert report["native_crash_scenarios"] == (["combined"] if crash else [])
    assert report["root_cause_confirmed"] is False
    assert report["qt_issue_544_resolved"] is False


def test_wrong_runtime_sha_is_rejected(tmp_path):
    _write_artifacts(tmp_path, sha="b" * 40)
    with pytest.raises(ValueError, match="source commit"):
        check_qt_replay_evidence.verify_replay_evidence(tmp_path, SHA)


def test_wrong_child_selector_is_rejected(tmp_path):
    _write_artifacts(tmp_path)
    path = tmp_path / "results.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["results"][0]["selectors"] = ["tests/fake.py::fake"]
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="trusted plan"):
        check_qt_replay_evidence.verify_replay_evidence(tmp_path, SHA)


def test_claiming_success_after_native_crash_is_rejected(tmp_path):
    _write_artifacts(tmp_path, statuses=["native_crash"])
    path = tmp_path / "results.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["all_passed"] = True
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="all_passed"):
        check_qt_replay_evidence.verify_replay_evidence(tmp_path, SHA)


def test_missing_log_and_nonwindows_runtime_are_rejected(tmp_path):
    _write_artifacts(tmp_path)
    (tmp_path / "iteration-01-combined.txt").unlink()
    with pytest.raises(ValueError, match="trusted plan"):
        check_qt_replay_evidence.verify_replay_evidence(tmp_path, SHA)
    _write_artifacts(tmp_path)
    path = tmp_path / "native-runtime.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["os"] = "Linux"
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="Windows"):
        check_qt_replay_evidence.verify_replay_evidence(tmp_path, SHA)


def test_cli_refuses_malformed_json_without_partial_report(tmp_path, capsys):
    (tmp_path / "native-runtime.json").write_text("{bad", encoding="utf-8")
    assert check_qt_replay_evidence.main([
        "--artifact-dir", str(tmp_path), "--commit", SHA,
    ]) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "rejected" in captured.err


def test_inconsistent_native_crash_exit_code_is_rejected(tmp_path):
    _write_artifacts(tmp_path, statuses=["native_crash"])
    path = tmp_path / "results.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["results"][0]["exit_code"] = 0
    data["results"][0]["windows_exit_hex"] = "0x00000000"
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="inconsistent exit"):
        check_qt_replay_evidence.verify_replay_evidence(tmp_path, SHA)


def test_boolean_schema_and_missing_versions_are_rejected(tmp_path):
    _write_artifacts(tmp_path)
    runtime_path = tmp_path / "native-runtime.json"
    runtime = json.loads(runtime_path.read_text(encoding="utf-8"))
    runtime["packages"].pop("shiboken6")
    runtime_path.write_text(json.dumps(runtime), encoding="utf-8")
    with pytest.raises(ValueError, match="package versions"):
        check_qt_replay_evidence.verify_replay_evidence(tmp_path, SHA)
    _write_artifacts(tmp_path)
    path = tmp_path / "results.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["schema_version"] = True
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="schema"):
        check_qt_replay_evidence.verify_replay_evidence(tmp_path, SHA)


def test_malformed_unhashable_status_fails_closed(tmp_path):
    _write_artifacts(tmp_path)
    path = tmp_path / "results.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["results"][0]["status"] = ["passed"]
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="trusted plan"):
        check_qt_replay_evidence.verify_replay_evidence(tmp_path, SHA)


def test_redirected_results_json_is_rejected(tmp_path, monkeypatch):
    """A JSON link must not be followed even if its target looks valid."""
    import stat
    from pathlib import Path
    from types import SimpleNamespace

    _write_artifacts(tmp_path)
    real_lstat = Path.lstat
    target = tmp_path / "results.json"

    def pretend_json_symlink(path):
        if path == target:
            return SimpleNamespace(st_mode=stat.S_IFLNK | 0o777)
        return real_lstat(path)

    monkeypatch.setattr(Path, "lstat", pretend_json_symlink)
    with pytest.raises(ValueError, match="redirected replay artifact"):
        check_qt_replay_evidence.verify_replay_evidence(tmp_path, SHA)


def test_reparse_log_file_is_rejected_on_any_runner(tmp_path, monkeypatch):
    """Model a Windows reparse-point file without requiring admin symlink rights."""
    import stat
    from pathlib import Path
    from types import SimpleNamespace

    _write_artifacts(tmp_path)
    real_lstat = Path.lstat
    target = tmp_path / "iteration-01-combined.txt"

    def pretend_windows_reparse(path):
        if path == target:
            return SimpleNamespace(
                st_mode=stat.S_IFREG | 0o644,
                st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT,
            )
        return real_lstat(path)

    monkeypatch.setattr(Path, "lstat", pretend_windows_reparse)
    with pytest.raises(ValueError, match="trusted plan"):
        check_qt_replay_evidence.verify_replay_evidence(tmp_path, SHA)


def test_missing_results_file_rejected_without_partial_report(tmp_path, capsys):
    _write_artifacts(tmp_path)
    (tmp_path / "results.json").unlink()
    assert check_qt_replay_evidence.main([
        "--artifact-dir", str(tmp_path), "--commit", SHA,
    ]) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "Missing or redirected" in captured.err


@pytest.mark.parametrize(
    ("field", "invalid_value"),
    [
        ("python_version", None),
        ("python_version", "  "),
        ("os_release", None),
        ("os_release", ""),
        ("machine", None),
        ("machine", "  "),
    ],
)
def test_missing_or_empty_windows_identity_rejects_replay(
    tmp_path, field, invalid_value
):
    _write_artifacts(tmp_path)
    path = tmp_path / "native-runtime.json"
    runtime = json.loads(path.read_text(encoding="utf-8"))
    runtime[field] = invalid_value
    path.write_text(json.dumps(runtime), encoding="utf-8")
    with pytest.raises(ValueError, match=f"Windows runtime identity: {field}"):
        check_qt_replay_evidence.verify_replay_evidence(tmp_path, SHA)


@pytest.mark.parametrize("platform_label", [None, "", "C:\\private\\qt", "offscreen:/secret"])
def test_raw_or_missing_qt_platform_cannot_be_certified(tmp_path, platform_label):
    _write_artifacts(tmp_path)
    path = tmp_path / "native-runtime.json"
    runtime = json.loads(path.read_text(encoding="utf-8"))
    runtime["qt_test_platform"] = platform_label
    path.write_text(json.dumps(runtime), encoding="utf-8")
    with pytest.raises(ValueError, match="normalized Qt test platform"):
        check_qt_replay_evidence.verify_replay_evidence(tmp_path, SHA)


@pytest.mark.parametrize("platform_label", ["offscreen", "windows", "minimal", "other"])
def test_capture_normalized_qt_platform_labels_are_accepted(tmp_path, platform_label):
    _write_artifacts(tmp_path)
    path = tmp_path / "native-runtime.json"
    runtime = json.loads(path.read_text(encoding="utf-8"))
    runtime["qt_test_platform"] = platform_label
    path.write_text(json.dumps(runtime), encoding="utf-8")
    report, status = check_qt_replay_evidence.verify_replay_evidence(tmp_path, SHA)
    assert status == 0
    assert report["root_cause_confirmed"] is False

@pytest.mark.parametrize(
    "package",
    ["PySide6", "PySide6-Addons", "PySide6-Essentials", "shiboken6"],
)
def test_mixed_pyside_binding_versions_rejected_as_incomparable_evidence(
    tmp_path, package
):
    _write_artifacts(tmp_path)
    runtime_path = tmp_path / "native-runtime.json"
    runtime = json.loads(runtime_path.read_text(encoding="utf-8"))
    runtime["packages"][package] = "6.11.0"
    runtime_path.write_text(json.dumps(runtime), encoding="utf-8")
    with pytest.raises(ValueError, match="Inconsistent PySide6/shiboken6"):
        check_qt_replay_evidence.verify_replay_evidence(tmp_path, SHA)


def test_coherent_pyside_bindings_allow_independent_numpy_and_pyqtgraph_versions(
    tmp_path,
):
    _write_artifacts(tmp_path)
    runtime_path = tmp_path / "native-runtime.json"
    runtime = json.loads(runtime_path.read_text(encoding="utf-8"))
    for package in ("PySide6", "PySide6-Addons", "PySide6-Essentials", "shiboken6"):
        runtime["packages"][package] = "6.11.1"
    runtime["packages"]["numpy"] = "2.3.4"
    runtime["packages"]["pyqtgraph"] = "0.14.0"
    runtime["qt_runtime_version"] = "6.11.1"
    runtime_path.write_text(json.dumps(runtime), encoding="utf-8")
    report, code = check_qt_replay_evidence.verify_replay_evidence(tmp_path, SHA)
    assert code == 0
    assert report["root_cause_confirmed"] is False

@pytest.mark.parametrize("package", sorted(NATIVE_PACKAGES))
@pytest.mark.parametrize("version", ["", " ", "\t\n"])
def test_blank_native_package_version_cannot_certify_replay(tmp_path, package, version):
    _write_artifacts(tmp_path)
    path = tmp_path / "native-runtime.json"
    runtime = json.loads(path.read_text(encoding="utf-8"))
    runtime["packages"][package] = version
    path.write_text(json.dumps(runtime), encoding="utf-8")
    with pytest.raises(ValueError, match="Missing required native package versions"):
        check_qt_replay_evidence.verify_replay_evidence(tmp_path, SHA)


def test_nonblank_native_package_version_is_not_normalized_or_rewritten(tmp_path):
    _write_artifacts(tmp_path)
    path = tmp_path / "native-runtime.json"
    runtime = json.loads(path.read_text(encoding="utf-8"))
    runtime["packages"]["numpy"] = " 2.3.4 "
    path.write_text(json.dumps(runtime), encoding="utf-8")
    before = path.read_bytes()
    report, status = check_qt_replay_evidence.verify_replay_evidence(tmp_path, SHA)
    assert status == 0
    assert report["root_cause_confirmed"] is False
    assert path.read_bytes() == before

@pytest.mark.parametrize(
    ("artifact", "fragment", "duplicate"),
    [
        ("native-runtime.json", '"source_commit": "b" ,', "source_commit"),
        ("results.json", '"all_passed": false,', "all_passed"),
    ],
)
def test_duplicate_top_level_evidence_key_is_rejected(tmp_path, artifact, fragment, duplicate):
    _write_artifacts(tmp_path)
    path = tmp_path / artifact
    original = path.read_text(encoding="utf-8")
    path.write_text("{" + fragment + original[1:], encoding="utf-8")
    with pytest.raises(ValueError, match=f"Duplicate JSON evidence key: {duplicate}"):
        check_qt_replay_evidence.verify_replay_evidence(tmp_path, SHA)


def test_duplicate_nested_native_package_key_is_rejected(tmp_path):
    _write_artifacts(tmp_path)
    path = tmp_path / "native-runtime.json"
    original = path.read_text(encoding="utf-8")
    path.write_text(original.replace('"packages": {', '"packages": {"numpy": "other",', 1), encoding="utf-8")
    with pytest.raises(ValueError, match="Duplicate JSON evidence key: numpy"):
        check_qt_replay_evidence.verify_replay_evidence(tmp_path, SHA)


def test_duplicate_json_keys_cli_fails_without_success_report(tmp_path, capsys):
    _write_artifacts(tmp_path)
    path = tmp_path / "results.json"
    original = path.read_text(encoding="utf-8")
    path.write_text('{"all_passed": true,' + original[1:], encoding="utf-8")
    assert check_qt_replay_evidence.main([
        "--artifact-dir", str(tmp_path), "--commit", SHA,
    ]) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "Duplicate JSON evidence key" in captured.err


@pytest.mark.parametrize(
    ("status", "invalid_code"),
    [
        ("passed", 1 << 32),
        ("native_crash", 0x1C0000005),
        ("native_crash", 0xC0000005 - (1 << 32) - (1 << 32)),
    ],
)
def test_out_of_range_windows_exit_code_cannot_masquerade_as_valid_evidence(
    tmp_path, status, invalid_code
):
    _write_artifacts(tmp_path, statuses=[status])
    path = tmp_path / "results.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["results"][0]["exit_code"] = invalid_code
    data["results"][0]["windows_exit_hex"] = f"0x{invalid_code & 0xFFFFFFFF:08X}"
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="inconsistent exit evidence"):
        check_qt_replay_evidence.verify_replay_evidence(tmp_path, SHA)


@pytest.mark.parametrize("exit_code", [-1073741819, 0xC0000005])
def test_valid_signed_and_unsigned_windows_native_crash_codes_are_preserved(
    tmp_path, exit_code
):
    _write_artifacts(tmp_path, statuses=["native_crash"])
    path = tmp_path / "results.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["results"][0]["exit_code"] = exit_code
    data["results"][0]["windows_exit_hex"] = "0xC0000005"
    path.write_text(json.dumps(data), encoding="utf-8")
    report, code = check_qt_replay_evidence.verify_replay_evidence(tmp_path, SHA)
    assert code == 1
    assert report["native_crash_scenarios"] == ["combined"]


def test_empty_child_log_cannot_certify_success(tmp_path, capsys):
    _write_artifacts(tmp_path)
    log = tmp_path / "iteration-01-combined.txt"
    log.write_bytes(b"")
    assert check_qt_replay_evidence.main([
        "--artifact-dir", str(tmp_path), "--commit", SHA,
    ]) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "trusted plan" in captured.err


def test_nonempty_child_log_is_preserved_read_only(tmp_path):
    _write_artifacts(tmp_path)
    log = tmp_path / "iteration-01-combined.txt"
    before = log.read_bytes()
    report, code = check_qt_replay_evidence.verify_replay_evidence(tmp_path, SHA)
    assert code == 0
    assert report["diagnostic_status"] == "passed"
    assert log.read_bytes() == before

@pytest.mark.parametrize("blank", [b" ", b"\t\r\n", b" " * 20000])
def test_whitespace_only_child_log_cannot_certify_success(tmp_path, capsys, blank):
    _write_artifacts(tmp_path)
    log = tmp_path / "iteration-01-combined.txt"
    log.write_bytes(blank)
    before = log.read_bytes()
    assert check_qt_replay_evidence.main([
        "--artifact-dir", str(tmp_path), "--commit", SHA,
    ]) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "trusted plan" in captured.err
    assert log.read_bytes() == before


def test_child_log_with_late_diagnostic_bytes_remains_valid(tmp_path):
    _write_artifacts(tmp_path)
    log = tmp_path / "iteration-01-combined.txt"
    log.write_bytes(b" " * 20000 + b"native stack trace\n")
    before = log.read_bytes()
    report, code = check_qt_replay_evidence.verify_replay_evidence(tmp_path, SHA)
    assert code == 0
    assert report["diagnostic_status"] == "passed"
    assert log.read_bytes() == before


@pytest.mark.parametrize("filename", ["native-runtime.json", "results.json"])
@pytest.mark.parametrize("constant", ["NaN", "Infinity", "-Infinity"])
def test_nonfinite_json_evidence_is_rejected_without_mutation_or_success_report(
    tmp_path, capsys, filename, constant
):
    """Python json.loads accepts non-standard constants unless explicitly rejected."""
    _write_artifacts(tmp_path)
    path = tmp_path / filename
    original = path.read_text(encoding="utf-8")
    # A syntactically valid JSON object with a non-standard numeric constant,
    # including in a field otherwise ignored by the evidence validator.
    mutated = original[:-1] + ', "unexpected_numeric": ' + constant + "}"
    path.write_text(mutated, encoding="utf-8")
    before = path.read_bytes()
    with pytest.raises(ValueError, match="Non-finite JSON evidence constant"):
        check_qt_replay_evidence.verify_replay_evidence(tmp_path, SHA)
    assert check_qt_replay_evidence.main([
        "--artifact-dir", str(tmp_path), "--commit", SHA,
    ]) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "Non-finite JSON evidence constant" in captured.err
    assert path.read_bytes() == before


@pytest.mark.parametrize("crash", [False, True])
def test_archie_stale_context_evidence_preserves_exact_requested_profile(tmp_path, capsys, crash):
    profile = "archie-stale-context"
    _write_artifacts(tmp_path, profile=profile, mode="both", repetitions=1,
                     statuses=["passed"] * 5 + ["native_crash" if crash else "passed"])
    assert check_qt_replay_evidence.main([
        "--artifact-dir", str(tmp_path), "--commit", SHA,
        "--expected-profile", profile, "--expected-mode", "both",
        "--expected-repetitions", "1",
    ]) == int(crash)
    report = json.loads(capsys.readouterr().out)
    assert report["profile"] == profile
    assert report["completed"] == report["expected"] == 6
    assert report["native_crash_scenarios"] == (["combined"] if crash else [])
    assert report["root_cause_confirmed"] is False


@pytest.mark.parametrize("crash", [False, True])
def test_curve_picker_evidence_preserves_exact_requested_profile(tmp_path, capsys, crash):
    profile = "curve-picker-large-catalog"
    _write_artifacts(
        tmp_path, profile=profile, mode="both", repetitions=1,
        statuses=["passed", "passed", "native_crash" if crash else "passed"],
    )
    assert check_qt_replay_evidence.main([
        "--artifact-dir", str(tmp_path), "--commit", SHA,
        "--expected-profile", profile, "--expected-mode", "both",
        "--expected-repetitions", "1",
    ]) == int(crash)
    report = json.loads(capsys.readouterr().out)
    assert report["profile"] == profile
    assert report["completed"] == report["expected"] == 3
    assert report["native_crash_scenarios"] == (["combined"] if crash else [])
    assert report["root_cause_confirmed"] is False
