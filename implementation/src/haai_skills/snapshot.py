"""Active-snapshot inspection shared by every consumer of publication state."""

from __future__ import annotations

from .config import Config
from .errors import ValidationError
from .frontmatter import SKILL_FILENAME, SkillMetadata, parse_skill_markdown, validate_metadata
from .registry import SkillState


def snapshot_metadata(config: Config, entry: SkillState) -> SkillMetadata | None:
    """The approved metadata, always read from the active snapshot itself."""

    path = config.bundle_dir / str(entry.snapshot) / SKILL_FILENAME
    try:
        parsed = parse_skill_markdown(path.read_bytes().decode("utf-8"))
    except (OSError, UnicodeDecodeError, ValidationError):
        return None
    metadata, errors, _ = validate_metadata(parsed.metadata_raw, entry.name)
    return None if errors else metadata
