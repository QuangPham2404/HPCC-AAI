"""Thin read-only service layer between MCP tools and the library core.

Every MCP tool is a validated, sanitized wrapper over exactly one read-only
core function (SKILLS-DESIGN.md §8.1): the service holds no state of its own,
caches nothing (so publication changes are visible to the next call) and
exposes no administrative, write or execution capability. Error messages are
sanitized so remote clients never see the administrator's filesystem paths.
"""

from __future__ import annotations

from typing import Any

from .config import Config
from .errors import HaaiSkillsError, InvalidRequestError
from .retrieval import get_skill, get_skill_file, list_published
from .search import search_published

NAME_MAX_CHARS = 64


class SkillsService:
    """Stateless read-only access to one library instance."""

    def __init__(self, config: Config) -> None:
        self.config = config

    def sanitize(self, message: str) -> str:
        for prefix in (str(self.config.bundle_dir) + "/", str(self.config.bundle_dir)):
            message = message.replace(prefix, "<bundle>")
        return message

    @staticmethod
    def _check_name(name: Any) -> str:
        if not isinstance(name, str) or not name.strip():
            raise InvalidRequestError("name must be a non-empty skill name")
        if len(name) > NAME_MAX_CHARS:
            raise InvalidRequestError(f"name exceeds {NAME_MAX_CHARS} characters")
        return name

    def list_skills(self) -> dict[str, Any]:
        return {"skills": [skill.to_dict() for skill in list_published(self.config)]}

    def search_skills(self, query: Any) -> dict[str, Any]:
        return search_published(self.config, query).to_dict()

    def get_skill(self, name: Any, expected_revision: Any = None) -> dict[str, Any]:
        return get_skill(self.config, self._check_name(name), self._check_revision(expected_revision)).to_dict()

    def get_skill_file(self, name: Any, path: Any, expected_revision: Any = None) -> dict[str, Any]:
        return get_skill_file(
            self.config, self._check_name(name), path, self._check_revision(expected_revision)
        ).to_dict()

    @staticmethod
    def _check_revision(expected_revision: Any) -> str | None:
        if expected_revision is None:
            return None
        if not isinstance(expected_revision, str) or not expected_revision.strip():
            raise InvalidRequestError("expected_revision must be a revision string or null")
        return expected_revision

    def call(self, tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
        """Dispatch one validated tool call; library errors surface as
        InvalidRequestError with sanitized messages (never stack traces or
        host paths)."""

        handlers = {
            "list_skills": lambda: self.list_skills(),
            "search_skills": lambda: self.search_skills(arguments["query"]),
            "get_skill": lambda: self.get_skill(arguments["name"], arguments.get("expected_revision")),
            "get_skill_file": lambda: self.get_skill_file(
                arguments["name"], arguments["path"], arguments.get("expected_revision")
            ),
        }
        if tool not in handlers:
            raise InvalidRequestError(f"unknown tool {tool!r}")
        try:
            return handlers[tool]()
        except HaaiSkillsError as exc:
            raise InvalidRequestError(self.sanitize(str(exc))) from None
        except OSError as exc:
            raise InvalidRequestError(self.sanitize(f"filesystem error: {exc}")) from None
