"""In-memory registry for LibraryAdapterDefinitions and their visual block mappings."""

from __future__ import annotations

from esp_ide.adapters.models import AdapterBlockSpec, LibraryAdapterDefinition
from esp_ide.blocks.catalog import BUILTIN_BLOCKS, BlockCatalog


class AdapterRegistry:
    def __init__(self) -> None:
        self._adapters: dict[str, LibraryAdapterDefinition] = {}
        self._package_map: dict[str, str] = {}
        self._block_to_adapter: dict[str, tuple[LibraryAdapterDefinition, AdapterBlockSpec]] = {}

    def clear(self) -> None:
        self._adapters.clear()
        self._package_map.clear()
        self._block_to_adapter.clear()

    def register_adapter(self, adapter: LibraryAdapterDefinition, package_id: str) -> None:
        self._adapters[adapter.id] = adapter
        self._package_map[adapter.id] = package_id
        for blk in adapter.blocks:
            self._block_to_adapter[blk.type] = (adapter, blk)

    def list_adapters(self) -> list[LibraryAdapterDefinition]:
        return sorted(self._adapters.values(), key=lambda a: a.name)

    def get_adapter(self, adapter_id: str) -> LibraryAdapterDefinition | None:
        return self._adapters.get(adapter_id)

    def get_block_binding(
        self, block_type: str
    ) -> tuple[LibraryAdapterDefinition, AdapterBlockSpec] | None:
        return self._block_to_adapter.get(block_type)

    def package_for_adapter(self, adapter_id: str) -> str | None:
        return self._package_map.get(adapter_id)

    def build_block_catalog(self) -> BlockCatalog:
        """Build a unified BlockCatalog combining built-in blocks and all loaded adapter blocks."""
        catalog = BlockCatalog(list(BUILTIN_BLOCKS))
        for adapter in self.list_adapters():
            for blk in adapter.blocks:
                catalog.register(blk.to_block_definition())
        return catalog
