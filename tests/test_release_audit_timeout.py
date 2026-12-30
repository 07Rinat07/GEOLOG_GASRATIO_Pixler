"""Release audits must distinguish transient PyPI failures from actual findings."""
from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from tools import release_security_gate as gate


TIMEOUT = (
    "Traceback ...\nrequests.exceptions.ReadTimeout: HTTPSConnectionPool("
    "host='pypi.org', port=443): Read timed out. (read timeout=30)\n"
)


@pytest.mark.parametrize(("name", "fmt"), [("dependency-audit", "json"), ("sbom", "cyclonedx-json")])
@pytest.mark.parametrize("retry_exit", [0, 1])
def test_one_pypi_retry_preserves_evidence_and_final_exit(tmp_path, monkeypatch, name, fmt, retry_exit):
    calls = []
    report = tmp_path / "report.json"
    report.write_text("stale", encoding="utf-8")
    lock = tmp_path / "release.lock"

    def run(command, **kwargs):
        calls.append(command)
        assert not report.exists()
        if len(calls) == 1 or retry_exit:
            return subprocess.CompletedProcess(command, 1, TIMEOUT)
        Path(command[command.index("--output") + 1]).write_text("{}", encoding="utf-8")
        return subprocess.CompletedProcess(command, 0, "complete")

    monkeypatch.setattr(gate.subprocess, "run", run)
    result = gate._run_audit(name, lock, report, fmt)
    assert len(calls) == 2
    assert calls[0][:-1] == calls[1][:-1]
    assert [cmd[cmd.index("--timeout") + 1] for cmd in calls] == ["30", "60"]
    assert "--require-hashes" in calls[1] and "--no-deps" in calls[1]
    assert calls[1][calls[1].index("--format") + 1] == fmt
    assert calls[1][calls[1].index("--requirement") + 1] == str(lock)
    assert result.exit_code == retry_exit and result.command == calls[1]
    assert (tmp_path / "report.json.timeout.log").read_text() == TIMEOUT
    assert (tmp_path / "report.json.log").read_text() == (TIMEOUT if retry_exit else "complete")


@pytest.mark.parametrize(("error", "findings"), [
    ("Found 1 known vulnerability", True),
    (TIMEOUT, True),
    ("Hash mismatch", False),
    ("", False),
    (TIMEOUT.replace("pypi.org", "other.invalid"), False),
    (TIMEOUT + "audit failed validation", False),
])
def test_audit_does_not_retry_findings_or_other_failures(tmp_path, monkeypatch, error, findings):
    calls = []
    report = tmp_path / "report.json"

    def run(command, **kwargs):
        calls.append(command)
        if findings:
            report.write_text('{"vulns":["example"]}', encoding="utf-8")
        return subprocess.CompletedProcess(command, 1, error)

    monkeypatch.setattr(gate.subprocess, "run", run)
    assert not gate._run_audit("dependency-audit", tmp_path / "release.lock", report, "json").passed
    assert len(calls) == 1
    assert report.exists() == findings
