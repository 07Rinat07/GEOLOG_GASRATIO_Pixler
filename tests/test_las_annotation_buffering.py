from pathlib import Path
import tracemalloc

import pytest

from geoworkbench.services.las_geology_metadata import (
    LasGeologyDescription,
    LasGeologyMetadata,
    append_las_geology_metadata,
    geology_metadata_from_las_bytes,
    render_las_geology_metadata_section,
)
from geoworkbench.services.rock_code_dictionary import (
    RockCodeDictionary,
    RockCodeEntry,
    append_las_dictionary,
    dictionary_from_las_bytes,
    render_las_dictionary_section,
)


_LEGACY_LAS = Path(__file__).parent / "fixtures" / "las_geology" / "legacy_annotations.las"
_LEGACY_GEOLOGY, _LEGACY_DICTIONARY = (
    line for line in _LEGACY_LAS.read_bytes().splitlines() if line.startswith(b"~Other ")
)


def _dictionary() -> RockCodeDictionary:
    return RockCodeDictionary("Synthetic", "Synthetic", (
        RockCodeEntry(5, "las-code-5", "5", "Песчаник", "Құмтас",
                      "Sandstone", "clastic", "#c9a66b", "sand_dots"),
    ))


def _metadata(text: str) -> LasGeologyMetadata:
    return LasGeologyMetadata(
        "Synthetic", {1: LasGeologyDescription(1, 100.0, 102.0, text)},
        (), {}, {},
    )


def test_historical_las_is_readable_but_new_annotations_use_current_headers(tmp_path):
    legacy = _LEGACY_LAS.read_bytes()
    metadata = geology_metadata_from_las_bytes(legacy)
    assert metadata is not None and metadata.description(1) == "Old"
    assert dictionary_from_las_bytes(legacy) == _dictionary()

    path = tmp_path / "current.las"
    path.write_bytes(b"~Version\n VERS. 2.0\n~ASCII\n100 5\n")
    append_las_dictionary(path, _dictionary())
    append_las_geology_metadata(path, _metadata("New"))
    raw = path.read_bytes()
    assert _LEGACY_GEOLOGY not in raw and _LEGACY_DICTIONARY not in raw
    assert [line for line in raw.splitlines() if line.startswith(b"~Other ")] == [
        b"~Other STRATOVEY STUDIO Rock Dictionary",
        b"~Other STRATOVEY STUDIO Geology Metadata",
    ]


@pytest.mark.parametrize("newline", [b"\n", b"\r\n"])
@pytest.mark.parametrize("final_newline", [False, True])
def test_annotation_buffering_preserves_legacy_bytes(
    tmp_path: Path, newline: bytes, final_newline: bool,
) -> None:
    header = newline.join((b"~Version", b" VERS. 2.0", b"~Other",
                           "Исходные данные".encode("cp1251"))) + newline
    data = newline.join((b"~ASCII", b"100.0 1.23", b"101.0 -999.25"))
    if final_newline:
        data += newline
    previous = _metadata("Старое описание")
    current = _metadata("Новое описание")
    old_section = render_las_geology_metadata_section(previous, newline=newline)
    expected_section = render_las_geology_metadata_section(current, newline=newline)
    dictionary = _dictionary()
    dictionary_section = render_las_dictionary_section(dictionary, newline=newline)

    path = tmp_path / "synthetic.las"
    path.write_bytes(header + old_section + data)
    append_las_dictionary(path, dictionary)
    append_las_geology_metadata(path, current)
    actual = path.read_bytes()
    assert actual == header + dictionary_section + expected_section + data + (
        b"" if final_newline else newline
    )
    assert dictionary_from_las_bytes(actual) == dictionary
    assert geology_metadata_from_las_bytes(actual) == geology_metadata_from_las_bytes(
        expected_section
    )


@pytest.mark.parametrize("newline", [b"\n", b"\r\n"])
@pytest.mark.parametrize("final_newline", [False, True])
@pytest.mark.parametrize("old_header", [None, _LEGACY_GEOLOGY,
                                       b"~Other STRATOVEY STUDIO Geology Metadata", b"~Other information"])
def test_geology_replacement_preserves_vendor_sections(
    tmp_path: Path, newline: bytes, final_newline: bool, old_header: bytes | None,
) -> None:
    header = b"~Version" + newline + b" VERS. 2.0" + newline
    vendor = newline.join((
        b"~Other Vendor Block",
        b"# Reference GEOWORKBENCH_GEOLOGY_METADATA",
        b"VENDOR_CODE. 42",
        "Описание".encode("cp1251"),
        b"~Other Vendor Notes",
        b"# GEOWORKBENCH_GEOLOGY_METADATA schema=1",
        b"VENDOR_CODE. 43",
        b"",
    ))
    data = newline.join((b"~ASCII", b"100.0  1.23", b"101.0 -999.25"))
    if final_newline:
        data += newline
    old = b""
    if old_header is not None:
        section = render_las_geology_metadata_section(_metadata("Old"), newline=newline)
        old = old_header + newline + section.partition(newline)[2]
    current = _metadata("New")
    expected = render_las_geology_metadata_section(current, newline=newline)
    path = tmp_path / "vendor.las"
    path.write_bytes(header + old + vendor + data)
    for _ in range(2):
        append_las_geology_metadata(path, current)
        actual = path.read_bytes()
        assert actual == header + vendor + expected + data
        assert geology_metadata_from_las_bytes(actual) == geology_metadata_from_las_bytes(expected)


@pytest.mark.parametrize("newline", [b"\n", b"\r\n"])
def test_geology_replacement_keeps_user_lines_in_shared_section(tmp_path: Path, newline: bytes) -> None:
    old = render_las_geology_metadata_section(_metadata("Old"), newline=newline)
    header, _, payload = old.partition(newline)
    vendor = b"~Other Vendor Archive" + newline + payload
    notes = b"VENDOR_CODE. 42  " + newline + b"# Keep this note" + newline
    data = b"~ASCII" + newline + b"# Reference GEOWORKBENCH_GEOLOGY_METADATA" + newline + b"100 1"
    current = _metadata("New")
    expected = render_las_geology_metadata_section(current, newline=newline)
    path = tmp_path / "shared.las"
    path.write_bytes(vendor + old + notes + data)
    append_las_geology_metadata(path, current)
    assert path.read_bytes() == vendor + header + newline + notes + expected + data


@pytest.mark.parametrize("newline", [b"\n", b"\r\n"])
@pytest.mark.parametrize("after_ascii", [False, True])
@pytest.mark.parametrize("header", [_LEGACY_GEOLOGY,
                                    b"~Other STRATOVEY STUDIO Geology Metadata", b"~Other information"])
def test_vendor_archive_never_overrides_geology(tmp_path, newline, after_ascii, header):
    old = render_las_geology_metadata_section(_metadata("Archived"), newline=newline)
    new = render_las_geology_metadata_section(_metadata("New"), newline=newline)
    vendor = b"~Other Vendor Archive" + newline + old.partition(newline)[2]
    current = header + newline + new.partition(newline)[2]
    data = b"~ASCII" + newline + b"100 1" + newline
    prefix = b"~Version" + newline + b" VERS. 2.0" + newline
    raw = prefix + current + (data + vendor if after_ascii else vendor + data)
    path = tmp_path / "archive.las"
    path.write_bytes(raw)
    append_las_geology_metadata(path, _metadata("New"))
    actual = path.read_bytes()
    assert actual == prefix + (new + data + vendor if after_ascii else vendor + new + data)
    assert geology_metadata_from_las_bytes(actual) == geology_metadata_from_las_bytes(new)
    assert geology_metadata_from_las_bytes(raw) == geology_metadata_from_las_bytes(new)
    assert geology_metadata_from_las_bytes(vendor) is None


@pytest.mark.parametrize("newline", [b"\n", b"\r\n"])
@pytest.mark.parametrize("after_ascii", [False, True])
@pytest.mark.parametrize("header", [_LEGACY_DICTIONARY,
                                    b"~Other STRATOVEY STUDIO Rock Dictionary", b"~Other information"])
def test_vendor_archive_never_overrides_dictionary(tmp_path, newline, after_ascii, header):
    from dataclasses import replace

    current = _dictionary()
    archived = replace(current, name="Vendor Archive", entries=(replace(current.entries[0], source_code=42),))
    old = render_las_dictionary_section(archived, newline=newline)
    new = render_las_dictionary_section(current, newline=newline)
    vendor = b"~Other Vendor Archive" + newline + old.partition(newline)[2]
    data = b"~ASCII" + newline + b"100 1" + newline
    prefix = b"~Version" + newline + b" VERS. 2.0" + newline
    raw = prefix + (data + vendor if after_ascii else vendor + data)
    path = tmp_path / "archive.las"
    path.write_bytes(raw)
    append_las_dictionary(path, current)
    actual = path.read_bytes()
    assert actual == prefix + (new + data + vendor if after_ascii else vendor + new + data)
    assert dictionary_from_las_bytes(actual) == current
    assert dictionary_from_las_bytes(header + newline + new.partition(newline)[2]) == current
    assert dictionary_from_las_bytes(vendor) is None


def test_malformed_continuation_never_leaves_a_valid_prefix(tmp_path):
    malformed = render_las_geology_metadata_section(_metadata("Old")) + b"# GEOLOGY_ZLIB_BASE64_CONT=!\n"
    assert geology_metadata_from_las_bytes(malformed) is None
    data = b"~ASCII\n100 1"
    path = tmp_path / "partial.las"
    path.write_bytes(malformed + data)
    current = _metadata("New")
    append_las_geology_metadata(path, current)
    expected = render_las_geology_metadata_section(current)
    assert path.read_bytes() == malformed + expected + data
    assert geology_metadata_from_las_bytes(path.read_bytes()) == geology_metadata_from_las_bytes(expected)


@pytest.mark.parametrize("operation", [
    "dictionary", "dictionary-no-newline", "geology", "geology-replace", "readback",
])
def test_large_ascii_annotation_allocations_do_not_triple_input(
    tmp_path: Path, operation: str,
) -> None:
    path = tmp_path / "synthetic.las"
    dictionary = _dictionary()
    metadata = _metadata("Синтетический песчаник")
    header = b"~Version\n VERS. 2.0\n"
    data = b"~ASCII\n" + b"100.00 1.23456789\n" * 200_000
    dictionary_section = render_las_dictionary_section(dictionary)
    metadata_section = render_las_geology_metadata_section(metadata)
    if operation in ("dictionary", "dictionary-no-newline"):
        rows = data if operation == "dictionary" else data.rstrip(b"\n")
        path.write_bytes(header + rows)

        def run() -> None:
            append_las_dictionary(path, dictionary)
    elif operation in ("geology", "geology-replace"):
        previous = b""
        if operation == "geology-replace":
            previous = render_las_geology_metadata_section(_metadata("Previous"))
        path.write_bytes(header + previous + dictionary_section + data + previous)

        def run() -> None:
            append_las_geology_metadata(path, metadata)
    else:
        path.write_bytes(header + dictionary_section + metadata_section + data)

        def run() -> None:
            raw = path.read_bytes()
            assert dictionary_from_las_bytes(raw) == dictionary
            assert geology_metadata_from_las_bytes(raw) is not None

    # Measure Python allocations only; this is a structural memory bound, not
    # a platform-sensitive time limit or an assertion about total process RSS.
    assert not tracemalloc.is_tracing()
    tracemalloc.start()
    try:
        run()
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert peak < 1.7 * path.stat().st_size
    result = path.read_bytes()
    assert result.endswith(data)
    if operation.startswith("dictionary"):
        assert result == header + dictionary_section + data
    else:
        assert result == header + dictionary_section + metadata_section + data
