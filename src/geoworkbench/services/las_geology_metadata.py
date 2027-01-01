from __future__ import annotations

import base64
import binascii
import json
import math
from pathlib import Path
import re
import zlib
from dataclasses import dataclass, field
from typing import Any

from geoworkbench.brand import APPLICATION_DISPLAY_NAME
from geoworkbench.domain.models import Well
from geoworkbench.services.las_annotation_headers import annotation_header, readable_annotation_headers
from geoworkbench.services.lba_standard import (
    LBA_STANDARD_GROUPS,
    lba_color_code,
)


GEOLOGY_METADATA_SCHEMA = 1
_MARKER = b"GEOWORKBENCH_GEOLOGY_METADATA"
_PAYLOAD_PREFIX = b"# GEOLOGY_ZLIB_BASE64="
_PAYLOAD_CONT_PREFIX = b"# GEOLOGY_ZLIB_BASE64_CONT="
_ANNOTATION_TITLE = "Geology Metadata"
_SECTION_HEADER = annotation_header(_ANNOTATION_TITLE)
_SECTION_MARKER = b"# " + _MARKER + b" schema=1"
_METADATA_HEADERS = readable_annotation_headers(_ANNOTATION_TITLE)
_SECTION_START = re.compile(rb"[ \t]*~")
_METADATA_BODY = re.compile(
    rb"\r?\n" + re.escape(_SECTION_MARKER) + rb"\r?\n"
    + re.escape(_PAYLOAD_PREFIX) + rb"[A-Za-z0-9+/=]+"
    + rb"(?:\r?\n" + re.escape(_PAYLOAD_CONT_PREFIX) + rb"[A-Za-z0-9+/=]+)*"
    + rb"(?:\r?\n|$)"
)
_MAX_COMPRESSED_BYTES = 2 * 1024 * 1024
_MAX_ENCODED_BYTES = ((_MAX_COMPRESSED_BYTES + 2) // 3) * 4
_MAX_DECOMPRESSED_BYTES = 8 * 1024 * 1024
_MAX_LEGACY_HEADER_BYTES = 8 * 1024 * 1024
_MAX_DESCRIPTIONS = 100_000
_MAX_STRATIGRAPHY = 10_000
_MAX_TEXT = 4_000
_COLOR_PATTERN = re.compile(r"^#[0-9a-fA-F]{6}$")


@dataclass(frozen=True, slots=True)
class LasGeologyDescription:
    description_id: int
    top_depth: float
    bottom_depth: float
    text_ru: str
    text: str | None = None
    text_i18n: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class LasStratigraphyEntry:
    top_depth: float
    bottom_depth: float
    code: str
    name_ru: str
    rank: str | None = None
    color: str | None = None
    description_ru: str | None = None
    name: str | None = None
    description: str | None = None
    name_i18n: dict[str, str] = field(default_factory=dict)
    description_i18n: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class LasGeologyExportPlan:
    """One deterministic contract shared by LAS curves and portable metadata."""

    metadata: "LasGeologyMetadata"
    description_ids: dict[str, int]
    lithology_description_ids: dict[str, int]
    stratigraphy_codes: dict[str, int]
    lba_type_codes: dict[str, int]
    lba_color_codes: dict[str, int]


@dataclass(frozen=True, slots=True)
class LasGeologyMetadata:
    source: str
    descriptions: dict[int, LasGeologyDescription]
    stratigraphy: tuple[LasStratigraphyEntry, ...]
    lba_type_codes: dict[int, str]
    lba_color_codes: dict[int, str]
    schema_version: int = GEOLOGY_METADATA_SCHEMA
    legacy_plain: bool = False

    def description(self, description_id: int | None) -> str | None:
        if description_id is None:
            return None
        item = self.descriptions.get(description_id)
        return (item.text or item.text_ru) if item is not None else None

    def description_i18n(self, description_id: int | None) -> dict[str, str]:
        item = self.descriptions.get(description_id) if description_id is not None else None
        return dict(item.text_i18n) if item is not None else {}

    def lba_type(self, code: int | None) -> str | None:
        return self.lba_type_codes.get(code) if code is not None else None

    def lba_color(self, code: int | None) -> str | None:
        return self.lba_color_codes.get(code) if code is not None else None


def _metadata_body(raw: bytes, header: re.Match[bytes]) -> re.Match[bytes] | None:
    """Use the same ownership boundary for readback and replacement."""
    if header.group().strip() not in _METADATA_HEADERS:
        return None
    body = _METADATA_BODY.match(raw, header.end())
    if body is not None and raw.startswith(_PAYLOAD_CONT_PREFIX, body.end()):
        # Never accept or remove just the valid prefix of a malformed block.
        return None
    return body


def geology_metadata_from_las_bytes(raw: bytes) -> LasGeologyMetadata | None:
    """Read optional portable geology metadata without making LAS import fragile.

    Both the current compressed envelope and the earlier DIGITAL GEOLOG
    # STRAT / # DESC header contract are supported. Invalid optional metadata
    is ignored so it can never make a readable LAS fail to open.
    """

    if not isinstance(raw, bytes):
        return None
    if _MARKER in raw:
        section_matches = list(re.finditer(rb"(?m)^[ \t]*~[^\r\n]*", raw))
        for header in reversed(section_matches):
            body = _metadata_body(raw, header)
            if body is None:
                continue
            section = raw[header.end():body.end()]
            try:
                encoded = _payload_from_section(section)
                if encoded is None:
                    continue
                if len(encoded) > _MAX_ENCODED_BYTES:
                    continue
                compressed = base64.b64decode(encoded, validate=True)
                if len(compressed) > _MAX_COMPRESSED_BYTES:
                    continue
                payload = _decompress_bounded(compressed)
                decoded = json.loads(payload.decode("utf-8"))
                return _metadata_from_dict(decoded)
            except (
                binascii.Error,
                UnicodeDecodeError,
                ValueError,
                TypeError,
                json.JSONDecodeError,
                RecursionError,
                zlib.error,
            ):
                continue
    return _legacy_metadata_from_las_bytes(raw)


def _legacy_metadata_from_las_bytes(raw: bytes) -> LasGeologyMetadata | None:
    """Parse bounded legacy DIGITAL GEOLOG ~Other geology annotations."""

    header_probe = raw[: _MAX_LEGACY_HEADER_BYTES + 1]
    ascii_match = re.search(rb"(?mi)^[ \t]*~A(?:SCII)?\b", header_probe)
    if ascii_match is None:
        if len(raw) > _MAX_LEGACY_HEADER_BYTES:
            return None
        header = raw
    else:
        header = raw[: ascii_match.start()]
    if len(header) > _MAX_LEGACY_HEADER_BYTES:
        return None
    if b"# STRAT " not in header and b"# DESC " not in header:
        return None

    text: str | None = None
    for encoding in ("utf-8", "cp1251"):
        try:
            text = header.decode(encoding, errors="strict")
            break
        except UnicodeDecodeError:
            continue
    if text is None:
        return None

    descriptions: dict[int, LasGeologyDescription] = {}
    stratigraphy: list[LasStratigraphyEntry] = []
    source = "legacy DIGITAL GEOLOG LAS geology metadata"

    source_match = re.search(r"(?m)^# GEOLOGY_SOURCE=(.+)$", text)
    if source_match is not None:
        try:
            source = _bounded_text(source_match.group(1), "source", maximum=500)
        except ValueError:
            return None

    description_pattern = re.compile(
        r"(?m)^# DESC id=(\d+); top=([^;]+); bottom=([^;]+); text=(.*)$"
    )
    for match in description_pattern.finditer(text):
        if len(descriptions) >= _MAX_DESCRIPTIONS:
            return None
        try:
            description_id = int(match.group(1))
            top = _finite_depth(match.group(2), "description.top")
            bottom = _finite_depth(match.group(3), "description.bottom")
            text_ru = _bounded_text(match.group(4), "description.text_ru")
        except (TypeError, ValueError):
            return None
        if description_id < 1 or bottom <= top or description_id in descriptions:
            return None
        descriptions[description_id] = LasGeologyDescription(
            description_id=description_id,
            top_depth=top,
            bottom_depth=bottom,
            text_ru=text_ru,
        )

    stratigraphy_pattern = re.compile(
        r"(?m)^# STRAT id=(\d+); top=([^;]+); bottom=([^;]+); "
        r"code=([^;]+); rank=([^;]*); name=(.*)$"
    )
    for match in stratigraphy_pattern.finditer(text):
        if len(stratigraphy) >= _MAX_STRATIGRAPHY:
            return None
        try:
            top = _finite_depth(match.group(2), "stratigraphy.top")
            bottom = _finite_depth(match.group(3), "stratigraphy.bottom")
            code = _bounded_text(match.group(4), "stratigraphy.code", maximum=80)
            rank = _optional_text(match.group(5), maximum=80)
            name_ru = _bounded_text(match.group(6), "stratigraphy.name_ru", maximum=300)
        except (TypeError, ValueError):
            return None
        if bottom <= top:
            return None
        stratigraphy.append(
            LasStratigraphyEntry(
                top_depth=top,
                bottom_depth=bottom,
                code=code,
                name_ru=name_ru,
                rank=rank,
            )
        )

    if not descriptions and not stratigraphy:
        return None
    stratigraphy.sort(key=lambda item: (item.top_depth, item.bottom_depth, item.code))
    previous_by_rank: dict[str, LasStratigraphyEntry] = {}
    for item in stratigraphy:
        rank_key = (item.rank or "").strip().casefold()
        previous = previous_by_rank.get(rank_key)
        if previous is not None and item.top_depth < previous.bottom_depth:
            return None
        previous_by_rank[rank_key] = item
    return LasGeologyMetadata(
        source=source,
        descriptions=descriptions,
        stratigraphy=tuple(stratigraphy),
        lba_type_codes={},
        lba_color_codes={},
        legacy_plain=True,
    )


def _payload_from_section(section: bytes) -> str | None:
    chunks: list[str] = []
    encoded_size = 0
    for line in section.splitlines():
        payload: bytes | None = None
        if line.startswith(_PAYLOAD_PREFIX):
            chunks = []
            encoded_size = 0
            payload = line.removeprefix(_PAYLOAD_PREFIX)
        elif chunks and line.startswith(_PAYLOAD_CONT_PREFIX):
            payload = line.removeprefix(_PAYLOAD_CONT_PREFIX)
        if payload is None:
            continue
        encoded_size += len(payload)
        if encoded_size > _MAX_ENCODED_BYTES:
            raise ValueError("Embedded geology metadata exceeds the safe encoded size limit")
        chunks.append(payload.decode("ascii", errors="strict"))
    return "".join(chunks) if chunks else None


def _decompress_bounded(compressed: bytes) -> bytes:
    decompressor = zlib.decompressobj()
    payload = decompressor.decompress(
        compressed,
        _MAX_DECOMPRESSED_BYTES + 1,
    )
    if len(payload) > _MAX_DECOMPRESSED_BYTES or decompressor.unconsumed_tail:
        raise ValueError("Embedded geology metadata exceeds the safe size limit")
    payload += decompressor.flush()
    if len(payload) > _MAX_DECOMPRESSED_BYTES:
        raise ValueError("Embedded geology metadata exceeds the safe size limit")
    if not decompressor.eof or decompressor.unused_data:
        raise ValueError("Embedded geology metadata is not one complete zlib stream")
    return payload


def _metadata_from_dict(raw: Any) -> LasGeologyMetadata:
    if not isinstance(raw, dict):
        raise ValueError("Geology metadata must be a JSON object")
    if raw.get("schema_version") != GEOLOGY_METADATA_SCHEMA:
        raise ValueError("Unsupported geology metadata schema")

    source = _bounded_text(raw.get("source"), "source", maximum=500)
    descriptions = _descriptions_from_raw(raw.get("descriptions", {}))
    stratigraphy = _stratigraphy_from_raw(raw.get("stratigraphy", []))
    type_codes = _code_dictionary(raw.get("lba_type_codes", {}), "lba_type_codes")
    color_codes = _code_dictionary(
        raw.get("lba_color_codes", {}),
        "lba_color_codes",
    )
    return LasGeologyMetadata(
        source=source,
        descriptions=descriptions,
        stratigraphy=stratigraphy,
        lba_type_codes=type_codes,
        lba_color_codes=color_codes,
    )


def _descriptions_from_raw(raw: Any) -> dict[int, LasGeologyDescription]:
    if not isinstance(raw, dict) or len(raw) > _MAX_DESCRIPTIONS:
        raise ValueError("Invalid geology descriptions map")
    result: dict[int, LasGeologyDescription] = {}
    for key, value in raw.items():
        try:
            description_id = int(key)
        except (TypeError, ValueError) as exc:
            raise ValueError("Description ID must be an integer") from exc
        if description_id < 1 or not isinstance(value, dict):
            raise ValueError("Invalid geology description entry")
        top = _finite_depth(value.get("top"), "description.top")
        bottom = _finite_depth(value.get("bottom"), "description.bottom")
        if bottom <= top:
            raise ValueError("Description interval must have bottom > top")
        text_ru = _bounded_text(value.get("text_ru"), "description.text_ru")
        text = _optional_text(value.get("text"), maximum=_MAX_TEXT)
        localized = _localized_text_map(value.get("text_i18n", {}), "description.text_i18n")
        result[description_id] = LasGeologyDescription(
            description_id,
            top,
            bottom,
            text_ru,
            text=text,
            text_i18n=localized,
        )
    return result


def _stratigraphy_from_raw(raw: Any) -> tuple[LasStratigraphyEntry, ...]:
    if not isinstance(raw, list) or len(raw) > _MAX_STRATIGRAPHY:
        raise ValueError("Invalid stratigraphy metadata")
    result: list[LasStratigraphyEntry] = []
    for value in raw:
        if not isinstance(value, dict):
            raise ValueError("Invalid stratigraphy entry")
        top = _finite_depth(value.get("top"), "stratigraphy.top")
        bottom = _finite_depth(value.get("bottom"), "stratigraphy.bottom")
        if bottom <= top:
            raise ValueError("Stratigraphy interval must have bottom > top")
        code = _bounded_text(
            value.get("short") or value.get("code"),
            "stratigraphy.code",
            maximum=80,
        )
        name_ru = _bounded_text(
            value.get("name_ru"),
            "stratigraphy.name_ru",
            maximum=300,
        )
        rank = _optional_text(value.get("rank"), maximum=80)
        color = _optional_text(value.get("color"), maximum=7)
        if color is not None and not _COLOR_PATTERN.fullmatch(color):
            raise ValueError("Invalid stratigraphy color")
        description_ru = _optional_text(
            value.get("description_ru"),
            maximum=_MAX_TEXT,
        )
        name = _optional_text(value.get("name"), maximum=300)
        description = _optional_text(value.get("description"), maximum=_MAX_TEXT)
        name_i18n = _localized_text_map(
            value.get("name_i18n", {}), "stratigraphy.name_i18n", maximum=300,
        )
        description_i18n = _localized_text_map(
            value.get("description_i18n", {}), "stratigraphy.description_i18n",
        )
        result.append(
            LasStratigraphyEntry(
                top_depth=top,
                bottom_depth=bottom,
                code=code,
                name_ru=name_ru,
                rank=rank,
                color=color.lower() if color is not None else None,
                description_ru=description_ru,
                name=name,
                description=description,
                name_i18n=name_i18n,
                description_i18n=description_i18n,
            )
        )
    result.sort(key=lambda item: (item.top_depth, item.bottom_depth, item.code))
    previous_by_rank: dict[str, LasStratigraphyEntry] = {}
    for item in result:
        rank_key = (item.rank or "").strip().casefold()
        previous = previous_by_rank.get(rank_key)
        if previous is not None and item.top_depth < previous.bottom_depth:
            raise ValueError("Overlapping stratigraphy intervals of the same rank")
        previous_by_rank[rank_key] = item
    return tuple(result)


def _code_dictionary(raw: Any, label: str) -> dict[int, str]:
    if not isinstance(raw, dict) or len(raw) > 1_000:
        raise ValueError(f"Invalid {label}")
    result: dict[int, str] = {}
    for key, value in raw.items():
        try:
            code = int(key)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{label} key must be an integer") from exc
        if not 1 <= code <= 999_999:
            raise ValueError(f"{label} key is outside the supported range")
        result[code] = _bounded_text(value, label, maximum=80)
    return result


def _localized_text_map(
    raw: Any, label: str, *, maximum: int = _MAX_TEXT,
) -> dict[str, str]:
    if not isinstance(raw, dict) or len(raw) > 16:
        raise ValueError(f"{label} must contain at most 16 languages")
    result: dict[str, str] = {}
    for language, value in raw.items():
        if not isinstance(language, str) or not re.fullmatch(
            r"[a-zA-Z]{2,8}(?:-[a-zA-Z0-9]{1,8}){0,2}", language,
        ):
            raise ValueError(f"{label} has an invalid language tag")
        result[language] = _bounded_text(value, label, maximum=maximum)
    return result


def _source_localized_text(
    plain: str | None, localized: dict[str, str], label: str, *, maximum: int = _MAX_TEXT,
) -> tuple[str | None, str | None, dict[str, str]]:
    translated = _localized_text_map(
        {
            language: value for language, value in localized.items()
            if not isinstance(value, str) or value.strip()
        },
        label, maximum=maximum,
    )
    original = _optional_text(plain, maximum=maximum)
    selected = (
        original or translated.get("ru") or translated.get("en")
        or next(iter(translated.values()), None)
    )
    return selected, translated.get("ru") or selected, translated

def geology_export_plan_from_well(well: Well) -> LasGeologyExportPlan:
    """Build stable numeric carriers plus portable text dictionaries for one well."""

    description_ids: dict[str, int] = {}
    lithology_description_ids: dict[str, int] = {}
    descriptions: dict[int, LasGeologyDescription] = {}
    next_description_id = 1

    for interval in sorted(
        well.lithology,
        key=lambda item: (
            float(item.top_depth),
            float(item.bottom_depth),
            item.interval_id,
        ),
    ):
        text, text_ru, localized = _source_localized_text(
            interval.description, interval.description_i18n, "lithology.description_i18n",
        )
        if not text:
            continue
        lithology_description_ids[interval.interval_id] = next_description_id
        descriptions[next_description_id] = LasGeologyDescription(
            next_description_id,
            float(interval.top_depth),
            float(interval.bottom_depth),
            text_ru or text,
            text=text,
            text_i18n=localized,
        )
        next_description_id += 1

    for sample in sorted(
        well.cuttings,
        key=lambda item: (float(item.top_depth), float(item.bottom_depth), item.sample_id),
    ):
        text, text_ru, localized = _source_localized_text(
            sample.description, sample.description_i18n, "cuttings.description_i18n",
        )
        if not text:
            continue
        description_ids[sample.sample_id] = next_description_id
        descriptions[next_description_id] = LasGeologyDescription(
            next_description_id,
            float(sample.top_depth),
            float(sample.bottom_depth),
            text_ru or text,
            text=text,
            text_i18n=localized,
        )
        next_description_id += 1

    stratigraphy_codes: dict[str, int] = {}
    stratigraphy: list[LasStratigraphyEntry] = []
    for numeric_code, strat_interval in enumerate(
        sorted(
            well.stratigraphy,
            key=lambda item: (
                float(item.top_depth),
                float(item.bottom_depth),
                item.code,
                item.interval_id,
            ),
        ),
        start=1,
    ):
        stratigraphy_codes[strat_interval.interval_id] = numeric_code
        name, name_ru, name_i18n = _source_localized_text(
            strat_interval.name, strat_interval.name_i18n, "stratigraphy.name_i18n",
            maximum=300,
        )
        description, description_ru, description_i18n = _source_localized_text(
            strat_interval.description, strat_interval.description_i18n,
            "stratigraphy.description_i18n",
        )
        stratigraphy.append(
            LasStratigraphyEntry(
                top_depth=float(strat_interval.top_depth),
                bottom_depth=float(strat_interval.bottom_depth),
                code=(strat_interval.code or str(numeric_code)).strip(),
                name_ru=name_ru or _bounded_text(strat_interval.code or str(numeric_code), "stratigraphy.name_ru", maximum=300),
                rank=(strat_interval.rank or None),
                color=(strat_interval.color or "#dbeafe").lower(),
                description_ru=description_ru,
                name=name,
                description=description,
                name_i18n=name_i18n,
                description_i18n=description_i18n,
            )
        )

    # Standard type codes deliberately match the field LAS convention 1..5.
    lba_type_codes = {
        standard.type_id: standard.group
        for standard in LBA_STANDARD_GROUPS
    }
    metadata_type_codes = {
        standard.group: standard.code
        for standard in LBA_STANDARD_GROUPS
    }

    color_labels = sorted(
        {
            lba_color_code(sample.lba_color)
            for sample in well.cuttings
            if lba_color_code(sample.lba_color)
        }
    )
    lba_color_codes = {
        label: index
        for index, label in enumerate(color_labels, start=1)
    }
    metadata_color_codes = {
        index: label
        for label, index in lba_color_codes.items()
    }

    metadata = LasGeologyMetadata(
        source=f"{APPLICATION_DISPLAY_NAME} project geology",
        descriptions=descriptions,
        stratigraphy=tuple(stratigraphy),
        lba_type_codes=metadata_type_codes,
        lba_color_codes=metadata_color_codes,
    )
    return LasGeologyExportPlan(
        metadata=metadata,
        description_ids=description_ids,
        lithology_description_ids=lithology_description_ids,
        stratigraphy_codes=stratigraphy_codes,
        lba_type_codes=lba_type_codes,
        lba_color_codes=lba_color_codes,
    )


def render_las_geology_metadata_section(
    metadata: LasGeologyMetadata,
    *,
    newline: bytes = b"\n",
) -> bytes:
    """Render bounded portable geology metadata as one LAS ~Other section."""

    payload = {
        "schema_version": metadata.schema_version,
        "source": metadata.source,
        "descriptions": {
            str(key): {
                "top": item.top_depth,
                "bottom": item.bottom_depth,
                "text_ru": item.text_ru,
                **({"text": item.text} if item.text else {}),
                **({"text_i18n": item.text_i18n} if item.text_i18n else {}),
            }
            for key, item in sorted(metadata.descriptions.items())
        },
        "stratigraphy": [
            {
                "top": item.top_depth,
                "bottom": item.bottom_depth,
                "short": item.code,
                "name_ru": item.name_ru,
                **({"name": item.name} if item.name else {}),
                **({"name_i18n": item.name_i18n} if item.name_i18n else {}),
                **({"rank": item.rank} if item.rank else {}),
                **({"color": item.color} if item.color else {}),
                **(
                    {"description_ru": item.description_ru}
                    if item.description_ru
                    else {}
                ),
                **({"description": item.description} if item.description else {}),
                **({"description_i18n": item.description_i18n} if item.description_i18n else {}),
            }
            for item in metadata.stratigraphy
        ],
        "lba_type_codes": {
            str(key): value for key, value in sorted(metadata.lba_type_codes.items())
        },
        "lba_color_codes": {
            str(key): value for key, value in sorted(metadata.lba_color_codes.items())
        },
    }
    # Keep writer and reader in lockstep: an export must never contain optional
    # metadata which this same application would silently discard on import.
    _metadata_from_dict(payload)
    raw = json.dumps(
        payload,
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    if len(raw) > _MAX_DECOMPRESSED_BYTES:
        raise ValueError("Portable geology metadata exceeds the safe decoded size limit")
    compressed = zlib.compress(raw, 9)
    if len(compressed) > _MAX_COMPRESSED_BYTES:
        raise ValueError("Portable geology metadata exceeds the safe compressed size limit")
    encoded = base64.b64encode(compressed)
    if len(encoded) > _MAX_ENCODED_BYTES:
        raise ValueError("Portable geology metadata exceeds the safe encoded size limit")

    lines = [
        _SECTION_HEADER,
        _SECTION_MARKER,
    ]
    for offset in range(0, len(encoded), 72):
        prefix = (
            _PAYLOAD_PREFIX
            if offset == 0
            else _PAYLOAD_CONT_PREFIX
        )
        lines.append(prefix + encoded[offset : offset + 72])
    return newline.join(lines) + newline


def append_las_geology_metadata(
    path: str | Path,
    metadata: LasGeologyMetadata,
) -> Path:
    """Replace prior portable geology metadata and insert the current block."""

    target = Path(path)
    raw = target.read_bytes()
    newline = b"\r\n" if b"\r\n" in raw else b"\n"

    data_section = re.search(rb"(?im)^~A(?:SCII)?\b[^\r\n]*", raw)
    if data_section is None:
        raise ValueError("LAS ASCII section is missing")
    section = render_las_geology_metadata_section(metadata, newline=newline)

    # Plan all edits against the original offsets before opening for writing.
    # Views keep even the ASCII interval between two old blocks zero-copy.
    view = memoryview(raw)
    parts: list[memoryview | bytes] = []
    cursor = 0
    for match in re.finditer(rb"(?m)^[ \t]*~[^\r\n]*", raw):
        start = match.start()
        if start == data_section.start():
            parts.extend((view[cursor:start], section))
            cursor = start
            continue
        # A vendor comment may quote the marker. Only replace a complete
        # envelope under a known header, never an arbitrary matching section.
        body = _metadata_body(raw, match)
        if body is None:
            continue
        # Payload lines cannot cross a section boundary. Keep the header
        # when the next line belongs to the user rather than a new section.
        end = body.end()
        shared = end < len(raw) and not _SECTION_START.match(raw, end)
        keep_until = raw.index(b"\n", match.end(), end) + 1 if shared else start
        parts.append(view[cursor:keep_until])
        cursor = end
    parts.append(view[cursor:])
    with target.open("wb") as stream:
        stream.writelines(parts)
    return target


def _finite_depth(value: Any, label: str) -> float:
    if isinstance(value, bool):
        raise ValueError(f"{label} must be numeric")
    try:
        parsed = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{label} must be numeric") from exc
    if not math.isfinite(parsed):
        raise ValueError(f"{label} must be finite")
    return parsed


def _bounded_text(value: Any, label: str, *, maximum: int = _MAX_TEXT) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{label} must be text")
    text = value.strip()
    if not text or len(text) > maximum:
        raise ValueError(f"{label} is empty or too long")
    return text


def _optional_text(value: Any, *, maximum: int) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("Optional metadata text must be a string")
    text = value.strip()
    if not text:
        return None
    if len(text) > maximum:
        raise ValueError("Optional metadata text is too long")
    return text
