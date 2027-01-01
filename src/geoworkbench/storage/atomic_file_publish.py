"""Publish a completed staged export without silently replacing another file."""
from __future__ import annotations

import os
from pathlib import Path


def publish_staged_file(staged: str | Path, destination: str | Path, *, overwrite: bool) -> None:
    """Publish atomically according to the caller's explicit overwrite permission.

    The caller owns a fully written regular staging file in the destination
    directory and is responsible for removing it in a finally block. Windows
    rename refuses an existing destination. POSIX hard-link creation provides
    the same exclusive publication, including for dangling symlink names, and
    leaves the staging name for caller cleanup. If a filesystem cannot provide
    the exclusive operation, fail closed rather than falling back to replace.
    """
    if overwrite:
        os.replace(staged, destination)
    elif os.name == 'nt':
        os.rename(staged, destination)
    else:
        os.link(staged, destination)
