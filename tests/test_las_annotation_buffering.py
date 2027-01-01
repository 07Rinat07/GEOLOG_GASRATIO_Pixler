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


@pytest.mark.parametrize("operation", ["dictionary", "geology", "readback"])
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
    if operation == "dictionary":
        path.write_bytes(header + data)

        def run() -> None:
            append_las_dictionary(path, dictionary)
    elif operation == "geology":
        path.write_bytes(header + dictionary_section + data)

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
