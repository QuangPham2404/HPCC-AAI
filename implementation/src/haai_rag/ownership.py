"""Generated-state ownership validation.

Path containment (configuration validation) proves a storage directory is
inside the bundle; it does not prove the directory belongs to this RAG
instance. Ownership is established by a marker file inside the storage
directory, ``.haai_ownership.json``, carrying an instance identifier that is
also recorded in the indexing manifest:

- ``build`` generates a fresh instance id and writes it to both the marker
  and the manifest; the marker travels with the storage directory through
  every rebuild swap, backup and recovery rename, so ownership stays
  consistent across build/sync/rebuild and failure recovery.
- ``sync`` and ``rebuild`` only operate on existing storage that carries a
  marker matching the manifest's instance id. Derived rebuild directories
  (staging/backup/failed) are held to the same rule before destructive
  cleanup.
- ``adopt`` (maintenance.py) is the explicit, verified procedure for taking
  ownership of pre-marker ("legacy") databases: it only stamps a marker
  after confirming the storage is a readable database whose chunk IDs
  exactly match the bundle's manifest. Nothing is ever adopted blindly.
"""

from __future__ import annotations

import json
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import __version__
from .errors import StateError

MARKER_FILENAME = ".haai_ownership.json"
MARKER_VERSION = 1


def marker_path(storage_dir: str | Path) -> Path:
    return Path(storage_dir) / MARKER_FILENAME


def new_instance_id() -> str:
    return uuid.uuid4().hex


def write_marker(storage_dir: str | Path, instance_id: str) -> None:
    """Write the ownership marker atomically into a storage directory."""

    target = marker_path(storage_dir)
    tmp = target.with_name(target.name + ".tmp")
    payload = json.dumps(
        {
            "marker_version": MARKER_VERSION,
            "instance_id": instance_id,
            "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "haai_rag": __version__,
        },
        indent=2,
        sort_keys=True,
    )
    with open(tmp, "w", encoding="utf-8") as handle:
        handle.write(payload + "\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, target)


def inspect_marker(storage_dir: str | Path) -> tuple[str, str | None]:
    """Inspect the ownership marker of a directory.

    Returns ``(status, instance_id)`` with status one of ``absent``,
    ``invalid`` or ``present``. A present marker with unreadable or malformed
    content is reported as ``invalid`` — it is never treated as absent.
    """

    marker = marker_path(storage_dir)
    if not marker.exists():
        return ("absent", None)
    try:
        data = json.loads(marker.read_text(encoding="utf-8"))
        instance_id = data["instance_id"]
        if not isinstance(instance_id, str) or not instance_id:
            raise ValueError("empty instance_id")
        return ("present", instance_id)
    except (OSError, ValueError, KeyError, json.JSONDecodeError):
        return ("invalid", None)


def describe_ownership(storage_dir: str | Path, expected_instance_id: str | None) -> str:
    """Classify ownership for read-only reporting (never raises)."""

    status, marker_id = inspect_marker(storage_dir)
    if status == "absent":
        if expected_instance_id:
            return "missing_marker"
        return "legacy"
    if status == "invalid":
        return "invalid_marker"
    if not expected_instance_id:
        return "foreign"
    if marker_id != expected_instance_id:
        return "foreign"
    return "verified"


def require_owned_storage(
    storage_dir: str | Path,
    expected_instance_id: str | None,
    *,
    purpose: str,
) -> None:
    """Verify an existing non-empty directory is this instance's generated
    state; raise StateError with actionable guidance otherwise.

    ``expected_instance_id`` is the bundle's instance id from its manifest
    (None when the manifest is absent or predates ownership tracking).
    """

    directory = Path(storage_dir)
    if not directory.exists():
        return
    if directory.is_dir() and not any(directory.iterdir()):
        return

    status, marker_id = inspect_marker(directory)
    label = f"{purpose}: "
    if status == "invalid":
        raise StateError(
            label + f"storage directory {directory} has an unreadable ownership "
            f"marker; refusing to touch it — inspect the directory manually"
        )
    if status == "absent":
        raise StateError(
            label + f"storage directory {directory} is not empty and carries no "
            f"ownership marker, so it is not verified as this instance's "
            f"generated state. If it is a valid database created before "
            f"ownership tracking, verify it with 'haai-rag status' and run "
            f"'haai-rag adopt --bundle <bundle>'; otherwise point "
            f"storage.directory at a fresh location"
        )
    if expected_instance_id is None:
        raise StateError(
            label + f"storage directory {directory} carries an ownership marker "
            f"but the bundle's manifest has no instance id to verify it "
            f"against — refusing; inspect the bundle manually"
        )
    if marker_id != expected_instance_id:
        raise StateError(
            label + f"storage directory {directory} belongs to a different RAG "
            f"instance (ownership marker mismatch); refusing to overwrite or "
            f"delete another instance's generated state"
        )
