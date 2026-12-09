"""Common contract for every intelligence module.

Modules are plug-ins, not endpoints. Each one declares what it needs, returns a
uniform result, and may emit alerts. The API exposes them generically so adding
module #5 means writing one class, not touching the router.
"""

from abc import ABC, abstractmethod
from enum import StrEnum
from typing import Any

from sqlmodel import Session


class ModuleStatus(StrEnum):
    IMPLEMENTED = "implemented"
    PARTIAL = "partial"
    PLANNED = "planned"


class NotImplementedYet(Exception):
    """Raised by a planned module. The API turns this into a 501, not a fake answer."""


class ModuleResult(dict):
    """Uniform envelope: {module, generated_at, data, notes, confidence}."""


class AIModule(ABC):
    key: str
    name: str
    description: str
    status: ModuleStatus = ModuleStatus.PLANNED
    requires: list[str] = []  # data prerequisites, surfaced in /ai/modules

    @abstractmethod
    def run(self, session: Session, **kwargs: Any) -> ModuleResult: ...

    def meta(self) -> dict:
        return {
            "key": self.key,
            "name": self.name,
            "description": self.description,
            "status": self.status,
            "requires": self.requires,
        }


MODULES: dict[str, AIModule] = {}


def register(module: AIModule) -> AIModule:
    MODULES[module.key] = module
    return module
