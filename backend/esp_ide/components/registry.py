"""In-memory registry for component definitions loaded from packages."""

from __future__ import annotations

from esp_ide.components.models import ComponentDefinition


class ComponentRegistry:
    def __init__(self) -> None:
        self._components: dict[str, ComponentDefinition] = {}
        self._package_map: dict[str, str] = {}

    def clear(self) -> None:
        self._components.clear()
        self._package_map.clear()

    def register_component(self, component: ComponentDefinition, package_id: str) -> None:
        self._components[component.id] = component
        self._package_map[component.id] = package_id

    def list_components(self) -> list[ComponentDefinition]:
        return sorted(self._components.values(), key=lambda c: (c.category, c.name))

    def get_component(self, component_id: str) -> ComponentDefinition | None:
        return self._components.get(component_id)

    def package_for_component(self, component_id: str) -> str | None:
        return self._package_map.get(component_id)
