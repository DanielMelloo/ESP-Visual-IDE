"""Library adapter models mapping C++ library APIs to typed visual blocks (PRD Section 12)."""

from __future__ import annotations

from pydantic import BaseModel, Field

from esp_ide.blocks.models import BlockCategory, BlockDefinition, PortDefinition, PropertyDefinition
from esp_ide.core.provenance import Provenance


class AdapterBlockSpec(BaseModel):
    """Describes a visual block exposed by a library adapter and how it lowers to C++."""

    type: str = Field(..., description="Unique block type, e.g., 'module.dht.read_temp'.")
    title: str
    description: str = ""
    isr_safe: bool = False
    required_gpio_capability: str | None = None
    ports: list[PortDefinition] = Field(default_factory=list)
    properties: list[PropertyDefinition] = Field(default_factory=list)
    cpp_stmt_template: str | None = Field(
        default=None,
        description="C++ statement template with placeholders like {gpio}, {prop_key}, {input_port}.",
    )
    cpp_expr_template: str | None = Field(
        default=None,
        description="C++ expression template for pure data-output blocks.",
    )
    global_decl_template: str | None = Field(
        default=None,
        description="Optional global object declaration emitted once per instance/pin, e.g. 'DHT dht_{gpio}({gpio}, DHT22);'.",
    )

    def to_block_definition(self) -> BlockDefinition:
        return BlockDefinition(
            type=self.type,
            title=self.title,
            category=BlockCategory.MODULES,
            description=self.description,
            isr_safe=self.isr_safe,
            required_gpio_capability=self.required_gpio_capability,
            ports=self.ports,
            properties=self.properties,
        )


class LibraryAdapterDefinition(BaseModel):
    """Versioned adapter bridging an Arduino/PlatformIO C++ library to visual blocks."""

    schema_version: str = Field(default="1.0.0")
    id: str
    name: str
    library_name: str
    library_version: str = "1.0.0"
    platformio_lib_deps: list[str] = Field(default_factory=list)
    includes: list[str] = Field(default_factory=list, description="C++ headers, e.g. '<DHT.h>'")
    frameworks: list[str] = Field(default_factory=lambda: ["arduino"])
    mcu_families: list[str] = Field(default_factory=lambda: ["ESP32"])
    description: str = ""
    blocks: list[AdapterBlockSpec] = Field(default_factory=list)
    examples: list[str] = Field(default_factory=list)
    provenance: Provenance
