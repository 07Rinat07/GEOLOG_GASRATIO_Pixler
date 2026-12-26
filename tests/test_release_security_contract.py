from __future__ import annotations

import ast
import json
import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOCK = ROOT / "requirements" / "release.lock"
WORKFLOW = ROOT / ".github" / "workflows" / "release-gate.yml"
SECURITY_GATE = ROOT / "tools" / "release_security_gate.py"

EXPECTED_RUNTIME_PACKAGES = {
    "colorama",
    "defusedxml",
    "et-xmlfile",
    "etpproto",
    "etptypes",
    "fastavro",
    "lasio",
    "numpy",
    "openpyxl",
    "pydantic",
    "pymupdf",
    "pyqtgraph",
    "pyside6",
    "pyside6-addons",
    "pyside6-essentials",
    "shiboken6",
    "tifffile",
    "typing-extensions",
    "typingx",
    "tzdata",
    "websockets",
}


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _normalized_name(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def test_vulnerable_pillow_is_not_shipped_or_used_by_tests() -> None:
    project = tomllib.loads(_read(ROOT / "pyproject.toml"))["project"]
    requirements = project["dependencies"] + [
        item for extra in project["optional-dependencies"].values() for item in extra
    ]
    assert not any(re.match(r"(?i)^pillow\b", item) for item in requirements)
    for folder in ("src", "tests", "tools", "scripts"):
        for path in (ROOT / folder).rglob("*.py"):
            for node in ast.walk(ast.parse(_read(path), filename=str(path))):
                if isinstance(node, ast.Import):
                    assert all(alias.name.split(".")[0] != "PIL" for alias in node.names), path
                elif isinstance(node, ast.ImportFrom):
                    assert (node.module or "").split(".")[0] != "PIL", path


def test_security_dependencies_are_declared_separately() -> None:
    payload = tomllib.loads(_read(ROOT / "pyproject.toml"))
    security = payload["project"]["optional-dependencies"]["security"]
    assert any(item.startswith("pip-audit") for item in security)
    assert any(item.startswith("detect-secrets") for item in security)
    assert any(item.startswith("bandit") for item in security)


def test_release_lock_is_targeted_fully_pinned_and_hashed() -> None:
    text = _read(LOCK)
    assert "CPython 3.11" in text
    assert "Windows x86-64" in text

    requirement_starts = [
        line
        for line in text.splitlines()
        if line and not line.startswith(("#", " ", "-"))
    ]
    assert requirement_starts
    assert all("==" in line for line in requirement_starts)
    assert "--hash=sha256:" in text
    assert "-e " not in text
    assert "git+" not in text

    blocks = re.split(r"\n(?=[A-Za-z0-9_.-]+==)", text)
    requirements = [block for block in blocks if re.match(r"^[A-Za-z0-9_.-]+==", block)]
    assert requirements
    assert all("--hash=sha256:" in block for block in requirements)
    assert all(
        re.search(r"--hash=sha256:[0-9a-f]{64}(?:\s|$)", block)
        for block in requirements
    )

    names = {
        _normalized_name(block.split("==", 1)[0])
        for block in requirements
    }
    assert names == EXPECTED_RUNTIME_PACKAGES

    # The release lock targets CPython 3.11 on Windows x86-64.
    # websockets publishes both an sdist and platform wheels; uv selects
    # the cp311-win_amd64 wheel for this target, so its wheel hash must be
    # present and the source archive hash must not be used as the only hash.
    assert (
        "sha256:7421fad442de870a8cbf2287d1cad7e706ece0dbfeba5e911df132cbdc1cb56a"
        in text
    )
    assert (
        "sha256:db234eda965dcce15df96bb9709f587cd87d4d52aaf0e80e2f34ec04c7670c57"
        not in text
    )


def test_workflow_syncs_the_lock_and_uploads_four_artifact_groups() -> None:
    text = _read(WORKFLOW)
    assert text.count('version: "0.11.29"') == 3
    assert text.count(
        'astral-sh/setup-uv@08807647e7069bb48b6ef5acd8ec9567f424441b'
    ) == 3
    assert text.count("runs-on: windows-latest") == 3
    # Three job environments plus the isolated installed-wheel acceptance environment
    # must all consume the same fully hashed runtime lock.
    assert text.count("uv pip sync requirements/release.lock") == 4
    assert text.count("--require-hashes") == 4
    # Runtime packages come from the audited lock, never a later dev-tool override.
    locked_names = {
        _normalized_name(name)
        for name in re.findall(r"^([A-Za-z0-9_.-]+)==", _read(LOCK), re.MULTILINE)
    }
    workflow_pins = re.findall(r"\b([A-Za-z0-9_.-]+)==[0-9]", text)
    assert not locked_names.intersection(_normalized_name(name) for name in workflow_pins)
    assert "pip-audit==2.10.1" in text
    assert "detect-secrets==1.5.0" in text
    gate = _read(ROOT / "tools" / "release_security_gate.py")
    assert r"tests[\\/]golden_rendering" in gate
    assert r"(^|[\\/])(\.git|build" in gate
    assert r"([\\/]|$)" in gate
    assert r'r"\.(bmp|png|jpe?g|gif|webp|ico|pdf|docx|xlsx|zip|svg)$"' in gate
    assert r"uses:\s*[^@\s]+@[0-9a-f]{40}" in gate
    assert "detect-secrets" in gate
    assert r"etp12\\?\.secret" in gate
    assert r"witsml1411\\?\.password" in gate
    assert "hashed_secret" in gate
    assert "bandit==1.9.4" in text
    assert "tools/release_security_gate.py" in text
    assert "build/ci-artifacts/quality" in text
    assert "build/ci-artifacts/security" in text
    assert "build/ci-artifacts/windows-acceptance" in text
    assert "tools/windows_release_matrix.py" in text
    # Three mandatory release artifacts plus one optional native-crash diagnostic.
    # The diagnostic upload is not an extra release gate or a replacement.
    assert text.count("actions/upload-artifact@") == 4
    for artifact in (
        "release-quality-",
        "release-windows-acceptance-",
        "release-security-",
        "release-native-",
    ):
        assert text.count("name: " + artifact) == 1
    assert "persist-credentials: false" in text


def _quality_workflow_step(workflow: str, name: str) -> str:
    quality = workflow.split("\n  quality:\n", 1)[1].split(
        "\n  windows-acceptance:\n", 1
    )[0]
    anchor = f"      - name: {name}\n"
    assert quality.count(anchor) == 1
    return quality.split(anchor, 1)[1].split("\n      - name: ", 1)[0]


def test_native_dump_artifact_is_optional_bounded_and_windows_only() -> None:
    workflow = _read(WORKFLOW)
    configure = _quality_workflow_step(
        workflow, "Enable bounded Python native crash dumps"
    )
    upload = _quality_workflow_step(workflow, "Upload native crash diagnostics")
    quality = _quality_workflow_step(workflow, "Run quality checks and retain logs")

    assert '$env:GITHUB_ACTIONS -ne "true"' in configure
    assert '$env:RUNNER_OS -ne "Windows"' in configure
    assert r"LocalDumps\python.exe" in configure
    assert "DumpType -Value 1 -PropertyType DWord" in configure
    assert "DumpCount -Value 2 -PropertyType DWord" in configure

    assert "if: always()" in upload
    assert "actions/upload-artifact@" in upload
    assert "name: release-native-${{ github.run_id }}-${{ github.run_attempt }}" in upload
    assert "path: ${{ runner.temp }}/geolog-native-dumps/*.dmp" in upload
    assert "if-no-files-found: ignore" in upload
    assert "retention-days: 3" in upload

    # A missing dump cannot turn a failing quality subprocess into success.
    assert "scripts/run_tests.py -p no:cacheprovider" in quality
    assert "if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }" in quality


def test_quality_captures_native_qt_versions_before_running_pytest() -> None:
    workflow = _read(WORKFLOW)
    quality = workflow.split("\n  quality:\n", 1)[1].split(
        "\n  windows-acceptance:\n", 1
    )[0]
    capture = "      - name: Capture installed native Qt runtime identity\n"
    run_checks = "      - name: Run quality checks and retain logs\n"
    assert quality.count(capture) == 1
    assert quality.index(capture) < quality.index(run_checks)
    step = quality.split(capture, 1)[1].split("\n      - name: ", 1)[0]
    assert "tools/capture_windows_native_runtime.py" in step
    assert "build/ci-artifacts/quality/native-runtime.json" in step
    assert "github.event.pull_request.head.sha || github.sha" in step
    assert "if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }" in step


def test_security_gate_produces_required_machine_readable_reports() -> None:
    text = _read(SECURITY_GATE)
    for filename in (
        "dependency-audit.json",
        "sbom.cdx.json",
        "secret-scan.json",
        "bandit.json",
        "security-manifest.json",
    ):
        assert filename in text
    assert "--require-hashes" in text
    assert '"cyclonedx-json"' in text
    assert '"--all-files"' in text
    assert '"--no-verify"' in text


def test_secret_scan_keeps_structured_detectors_and_disables_entropy_noise() -> None:
    text = _read(ROOT / "tools" / "release_security_gate.py")
    assert '"--disable-plugin"' in text
    assert '"Base64HighEntropyString"' in text
    assert '"HexHighEntropyString"' in text
    assert "finding_summaries" in text


def test_repository_constructor_thumbnails_are_not_ignored() -> None:
    ignore = _read(ROOT / ".gitignore")
    assert "!resources/constructor_assets/**/thumbnails/*.png" in ignore
    assert "!src/geoworkbench/resources/constructor_assets/**/thumbnails/*.png" in ignore

    package_root = ROOT / "src" / "geoworkbench" / "resources" / "constructor_assets"
    manifests = (
        package_root / "lithology" / "manifest.json",
        package_root / "symbols" / "manifest.json",
    )
    for manifest in manifests:
        payload = json.loads(manifest.read_text(encoding="utf-8"))
        root = manifest.parent.parent
        for asset in payload["assets"]:
            thumbnail = asset.get("thumbnail_path")
            if thumbnail:
                assert (root / thumbnail).is_file(), thumbnail


def test_secret_report_parser_returns_safe_metadata_only(tmp_path: Path) -> None:
    from tools.release_security_gate import _parse_secret_findings

    report = tmp_path / "secret-scan.json"
    report.write_text(
        json.dumps(
            {
                "results": {
                    "src/example.py": [
                        {
                            "type": "GitHub Token",
                            "line_number": 12,
                            "hashed_secret": "not-exposed",
                        }
                    ]
                }
            }
        ),
        encoding="utf-8",
    )

    count, summaries = _parse_secret_findings(report)

    assert count == 1
    assert summaries == ("src/example.py:12: GitHub Token",)
    assert "not-exposed" not in summaries[0]


def test_repository_enforces_lf_for_platform_stable_text_contracts() -> None:
    attributes = _read(ROOT / ".gitattributes")
    assert "*.json text eol=lf" in attributes
    assert "*.svg text eol=lf" in attributes
    assert "*.png binary" in attributes


def test_windows_acceptance_uses_native_qt_on_windows_runner() -> None:
    workflow = _read(WORKFLOW)
    assert "runs-on: windows-latest" in workflow
    assert "--platform windows" in workflow
    assert "--platform offscreen" not in workflow


def test_secret_scan_exclusions_cover_only_known_false_positive_lines() -> None:
    import re

    from tools.release_security_gate import SECRET_SCAN_EXCLUDE_LINES

    pattern = re.compile(SECRET_SCAN_EXCLUDE_LINES)
    known_false_positives = (
        'detect-secrets==1.5.0',
        '"etp12.secret": "Password or bearer token",',
        '"witsml1411.password": "Password",',
        '"hashed_secret": "not-exposed",',
        'uses: actions/checkout@0123456789abcdef0123456789abcdef01234567',
    )
    assert all(pattern.search(line) for line in known_false_positives)
    assert pattern.search('api_key = "ghp_example_real_token_shape"') is None  # pragma: allowlist secret
    assert pattern.search('password = "operator-entered-value"') is None  # pragma: allowlist secret
