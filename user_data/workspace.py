"""Per-request scratch folder under /tmp, always cleaned up.

Lambda reuses /tmp across warm invocations, so each request gets its own
folder and removes it afterwards to avoid leaking files between users.
"""
from __future__ import annotations

import shutil
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path


@contextmanager
def request_workspace(request_id: str) -> Iterator[Path]:
    path = Path(tempfile.mkdtemp(prefix=f"bod_{request_id[:8]}_"))
    try:
        yield path
    finally:
        shutil.rmtree(path, ignore_errors=True)
