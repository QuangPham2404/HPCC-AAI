"""Safe YAML frontmatter parsing for ``SKILL.md`` files.

Follows the Agent Skills format (SKILLS-DESIGN.md §4.2): a ``SKILL.md`` is a
YAML frontmatter block delimited by ``---`` lines followed by the Markdown
instruction body. ``name`` and ``description`` are required; ``license``,
``compatibility``, ``metadata`` and ``allowed-tools`` are optional as defined
by the specification; ``category`` and ``scope`` are optional HAAI metadata
extensions used for administrative navigation. Unknown top-level keys are
reported (and ignored) rather than rejected, so newer specification fields do
not invalidate an otherwise valid package.

Parsing uses PyYAML's safe loader only (no arbitrary object construction) and
additionally refuses duplicate mapping keys, which PyYAML would otherwise
silently overwrite.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

import yaml

from .errors import ValidationError

SKILL_FILENAME = "SKILL.md"

NAME_PATTERN = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
NAME_MAX_CHARS = 64
DESCRIPTION_MAX_CHARS = 1024
COMPATIBILITY_MAX_CHARS = 500
LICENSE_MAX_CHARS = 200
CATEGORY_MAX_CHARS = 100
SCOPE_MAX_CHARS = 100
METADATA_MAX_ENTRIES = 64
METADATA_KEY_MAX_CHARS = 100
METADATA_VALUE_MAX_CHARS = 500

SPEC_FIELDS = ("name", "description", "license", "compatibility", "metadata", "allowed-tools")
HAAI_FIELDS = ("category", "scope")

FRONTMATTER_SEPARATOR = "---"


class _StrictSafeLoader(yaml.SafeLoader):
    """SafeLoader that refuses duplicate mapping keys."""


def _construct_mapping(loader: yaml.Loader, node: yaml.Node, deep: bool = False) -> dict[Any, Any]:
    mapping: dict[Any, Any] = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=deep)
        if key in mapping:
            raise yaml.constructor.ConstructorError(
                None, None, f"duplicate key {key!r} in mapping", key_node.start_mark
            )
        mapping[key] = loader.construct_object(value_node, deep=deep)
    return mapping


_StrictSafeLoader.add_constructor(
    yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _construct_mapping
)


@dataclass(frozen=True)
class Diagnostic:
    """One validation finding: an error (invalidates the package) or a
    warning (advisory; the package stays valid)."""

    severity: str
    code: str
    message: str
    path: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "severity": self.severity,
            "code": self.code,
            "message": self.message,
            "path": self.path,
        }


@dataclass(frozen=True)
class SkillMetadata:
    """Validated frontmatter of one skill package."""

    name: str
    description: str
    license: str | None = None
    compatibility: str | None = None
    allowed_tools: str | None = None
    category: str | None = None
    scope: str | None = None
    metadata: dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {"name": self.name, "description": self.description}
        for key in ("license", "compatibility", "allowed_tools", "category", "scope"):
            value = getattr(self, key)
            if value is not None:
                data[key] = value
        if self.metadata:
            data["metadata"] = dict(self.metadata)
        return data


@dataclass(frozen=True)
class ParsedSkill:
    """Result of parsing one ``SKILL.md``: frontmatter mapping and body."""

    metadata_raw: dict[str, Any]
    body: str
    warnings: tuple[Diagnostic, ...]


def parse_skill_markdown(text: str) -> ParsedSkill:
    """Split a ``SKILL.md`` into its raw frontmatter mapping and body.

    Raises ValidationError for a missing/unclosed frontmatter block, a
    non-mapping frontmatter, invalid YAML or duplicate keys.
    """

    if text.startswith("\ufeff"):
        text = text[1:]
    lines = text.splitlines()
    if not lines or lines[0].strip() != FRONTMATTER_SEPARATOR:
        raise ValidationError(
            "SKILL.md must start with a YAML frontmatter block delimited by '---' lines"
        )
    closing = None
    for index in range(1, len(lines)):
        if lines[index].strip() == FRONTMATTER_SEPARATOR:
            closing = index
            break
    if closing is None:
        raise ValidationError("SKILL.md frontmatter is not closed by a '---' line")
    frontmatter_text = "\n".join(lines[1:closing])
    body = "\n".join(lines[closing + 1 :])
    try:
        data = yaml.load(frontmatter_text, Loader=_StrictSafeLoader)
    except yaml.YAMLError as exc:
        raise ValidationError(f"invalid YAML frontmatter: {exc}") from exc
    if data is None:
        data = {}
    if not isinstance(data, dict):
        raise ValidationError(
            f"SKILL.md frontmatter must be a YAML mapping, got {type(data).__name__}"
        )
    keys: dict[Any, Any] = {}
    for key in data:
        if not isinstance(key, str):
            raise ValidationError(f"frontmatter keys must be strings, got {key!r}")
        keys[key] = data[key]
    return ParsedSkill(metadata_raw=keys, body=body, warnings=())


def _optional_string(data: dict[str, Any], key: str, max_chars: int) -> tuple[str | None, list[Diagnostic]]:
    if key not in data or data[key] is None:
        return None, []
    value = data[key]
    if not isinstance(value, str) or not value.strip():
        return None, [
            Diagnostic("error", "E_FIELD_INVALID", f"'{key}' must be a non-empty string, got {value!r}", SKILL_FILENAME)
        ]
    if len(value) > max_chars:
        return None, [
            Diagnostic(
                "error",
                "E_FIELD_TOO_LONG",
                f"'{key}' exceeds {max_chars} characters ({len(value)})",
                SKILL_FILENAME,
            )
        ]
    return value.strip(), []


def validate_metadata(
    data: dict[str, Any], directory_name: str
) -> tuple[SkillMetadata | None, list[Diagnostic], list[Diagnostic]]:
    """Validate frontmatter fields against the adopted package specification.

    Returns the validated metadata (None when a required field is invalid),
    the error list and advisory warnings. The name/directory identity check is
    part of this function because the specification defines the name as the
    parent directory name.
    """

    errors: list[Diagnostic] = []
    warnings: list[Diagnostic] = []
    name_ok = False
    description_ok = False

    name = data.get("name")
    if name is None:
        errors.append(Diagnostic("error", "E_NAME_MISSING", "frontmatter requires a 'name'", SKILL_FILENAME))
    elif not isinstance(name, str) or not NAME_PATTERN.match(name) or len(name) > NAME_MAX_CHARS:
        errors.append(
            Diagnostic(
                "error",
                "E_NAME_INVALID",
                f"'name' must be 1-{NAME_MAX_CHARS} characters of lowercase letters, digits and "
                f"single hyphens (no leading/trailing hyphen), got {name!r}",
                SKILL_FILENAME,
            )
        )
    elif name != directory_name:
        errors.append(
            Diagnostic(
                "error",
                "E_NAME_MISMATCH",
                f"frontmatter name {name!r} does not match the package directory name {directory_name!r}",
                SKILL_FILENAME,
            )
        )
    else:
        name_ok = True

    description = data.get("description")
    if description is None:
        errors.append(
            Diagnostic("error", "E_DESCRIPTION_MISSING", "frontmatter requires a 'description'", SKILL_FILENAME)
        )
    elif not isinstance(description, str) or not description.strip():
        errors.append(
            Diagnostic(
                "error", "E_DESCRIPTION_INVALID", f"'description' must be a non-empty string, got {description!r}", SKILL_FILENAME
            )
        )
    elif len(description) > DESCRIPTION_MAX_CHARS:
        errors.append(
            Diagnostic(
                "error",
                "E_DESCRIPTION_TOO_LONG",
                f"'description' exceeds {DESCRIPTION_MAX_CHARS} characters ({len(description)})",
                SKILL_FILENAME,
            )
        )
    else:
        description_ok = True
        if len(description.strip()) < 20:
            warnings.append(
                Diagnostic(
                    "warning",
                    "W_DESCRIPTION_SHORT",
                    "'description' is very short; describe what the skill does and when to use it "
                    "so agents can route tasks to it",
                    SKILL_FILENAME,
                )
            )

    license_value, found = _optional_string(data, "license", LICENSE_MAX_CHARS)
    errors.extend(found)
    compatibility, found = _optional_string(data, "compatibility", COMPATIBILITY_MAX_CHARS)
    errors.extend(found)
    allowed_tools, found = _optional_string(data, "allowed-tools", 500)
    errors.extend(found)
    category, found = _optional_string(data, "category", CATEGORY_MAX_CHARS)
    errors.extend(found)
    scope, found = _optional_string(data, "scope", SCOPE_MAX_CHARS)
    errors.extend(found)

    metadata: dict[str, str] = {}
    if data.get("metadata") is not None:
        raw = data["metadata"]
        if not isinstance(raw, dict):
            errors.append(
                Diagnostic("error", "E_FIELD_INVALID", f"'metadata' must be a mapping of strings, got {type(raw).__name__}", SKILL_FILENAME)
            )
        else:
            if len(raw) > METADATA_MAX_ENTRIES:
                errors.append(
                    Diagnostic(
                        "error",
                        "E_FIELD_INVALID",
                        f"'metadata' has more than {METADATA_MAX_ENTRIES} entries",
                        SKILL_FILENAME,
                    )
                )
            for key, value in raw.items():
                if not isinstance(key, str) or not key.strip() or len(key) > METADATA_KEY_MAX_CHARS:
                    errors.append(
                        Diagnostic("error", "E_FIELD_INVALID", f"'metadata' key must be a non-empty string of at most {METADATA_KEY_MAX_CHARS} characters, got {key!r}", SKILL_FILENAME)
                    )
                elif not isinstance(value, str) or len(value) > METADATA_VALUE_MAX_CHARS:
                    errors.append(
                        Diagnostic("error", "E_FIELD_INVALID", f"'metadata' value for {key!r} must be a string of at most {METADATA_VALUE_MAX_CHARS} characters, got {value!r}", SKILL_FILENAME)
                    )
                else:
                    metadata[key] = value

    if category is None and isinstance(metadata.get("category"), str):
        category = metadata["category"]
    if scope is None and isinstance(metadata.get("scope"), str):
        scope = metadata["scope"]

    unknown = sorted(key for key in data if key not in SPEC_FIELDS and key not in HAAI_FIELDS)
    for key in unknown:
        warnings.append(
            Diagnostic(
                "warning",
                "W_UNKNOWN_FIELD",
                f"unknown frontmatter key {key!r} is ignored by the library",
                SKILL_FILENAME,
            )
        )

    validated = None
    if name_ok and description_ok and isinstance(name, str) and isinstance(description, str):
        validated = SkillMetadata(
            name=name,
            description=description.strip(),
            license=license_value,
            compatibility=compatibility,
            allowed_tools=allowed_tools,
            category=category,
            scope=scope,
            metadata=metadata,
        )
    return validated, errors, warnings
