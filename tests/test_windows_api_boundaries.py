import sys

import pytest

from geoworkbench.services import process_metrics, witsml_credentials


def test_non_windows_memory_probe_does_not_load_windows_dlls(monkeypatch) -> None:
    monkeypatch.setattr(sys, "platform", "linux")
    assert process_metrics._windows_process_memory_snapshot() == process_metrics.ProcessMemorySnapshot(None, None)


def test_non_windows_credentials_reject_native_calls(monkeypatch) -> None:
    monkeypatch.setattr(sys, "platform", "linux")
    with pytest.raises(witsml_credentials.WitsmlCredentialStoreError, match="only on Windows"):
        witsml_credentials.WindowsCredentialManagerStore()
    with pytest.raises(witsml_credentials.WitsmlCredentialStoreError, match="only on Windows"):
        witsml_credentials._windows_last_error()
