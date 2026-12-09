"""Module registry. Importing this package registers every module."""

from app.ai.base import MODULES, AIModule, ModuleResult, ModuleStatus, NotImplementedYet, register  # noqa: F401
from app.ai import forecasting, risk, recall, transfers, clinical, assistant  # noqa: F401,E402

__all__ = ["MODULES", "AIModule", "ModuleResult", "ModuleStatus", "NotImplementedYet", "register"]
