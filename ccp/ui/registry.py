"""Registration and lazy creation of desktop application pages."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from PySide6.QtWidgets import QWidget


PageFactory = Callable[[], QWidget]


@dataclass(frozen=True, slots=True)
class ModuleDefinition:
    key: str
    label: str
    factory: PageFactory | None
    enabled: bool


class ModuleRegistry:
    def __init__(self) -> None:
        self._definitions: dict[str, ModuleDefinition] = {}

    def register(
        self,
        key: str,
        label: str,
        factory: PageFactory | None,
        *,
        enabled: bool = True,
    ) -> None:
        normalized_key = key.strip() if isinstance(key, str) else ""
        normalized_label = label.strip() if isinstance(label, str) else ""
        if not normalized_key:
            raise ValueError("module key is required")
        if not normalized_label:
            raise ValueError("module label is required")
        if normalized_key in self._definitions:
            raise ValueError(f"module is already registered: {normalized_key}")
        if enabled and factory is None:
            raise ValueError("enabled modules require a page factory")
        self._definitions[normalized_key] = ModuleDefinition(
            normalized_key,
            normalized_label,
            factory,
            enabled,
        )

    def definitions(self) -> tuple[ModuleDefinition, ...]:
        return tuple(self._definitions.values())

    def create(self, key: str) -> QWidget:
        try:
            definition = self._definitions[key]
        except KeyError as error:
            raise KeyError(f"unknown module: {key}") from error
        if not definition.enabled or definition.factory is None:
            raise ValueError(f"module is not available: {key}")
        page = definition.factory()
        if not isinstance(page, QWidget):
            raise TypeError("module factory must return a QWidget")
        return page

