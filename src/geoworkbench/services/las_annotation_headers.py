"""LAS annotation identity. Only the current display name is emitted."""
from typing import Final

from geoworkbench.brand import APPLICATION_DISPLAY_NAME


# Serialized producer identifier for reading and replacing historical LAS blocks.
_LEGACY_LAS_PRODUCER: Final = "GeoWorkbench"


def annotation_header(title: str) -> bytes:
    return f"~Other {APPLICATION_DISPLAY_NAME} {title}".encode("ascii")


def readable_annotation_headers(title: str) -> frozenset[bytes]:
    return frozenset((
        annotation_header(title),
        f"~Other {_LEGACY_LAS_PRODUCER} {title}".encode("ascii"),
        b"~Other information",
    ))
