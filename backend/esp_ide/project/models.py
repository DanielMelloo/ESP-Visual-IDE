"""Structured, canvas-independent project model (versioned JSON)."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any
from pydantic import BaseModel, Field

from esp_ide.blocks.models import BlockNode, GraphEdge, NodePosition, ProjectVariable


class GpioMode(str, Enum):
    UNASSIGNED = "unassigned"
    DIGITAL_IN = "digital_in"
    DIGITAL_OUT = "digital_out"
    PWM = "pwm"
    ADC = "adc"
    DAC = "dac"
    I2C_SDA = "i2c_sda"
    I2C_SCL = "i2c_scl"
    SPI_MOSI = "spi_mosi"
    SPI_MISO = "spi_miso"
    SPI_SCK = "spi_sck"
    SPI_CS = "spi_cs"
    UART_TX = "uart_tx"
    UART_RX = "uart_rx"
    TOUCH = "touch"
    INTERRUPT = "interrupt"


class PullMode(str, Enum):
    NONE = "none"
    PULL_UP = "pull_up"
    PULL_DOWN = "pull_down"


class InitialState(str, Enum):
    LOW = "low"
    HIGH = "high"
    FLOATING = "floating"


class GpioConfig(BaseModel):
    """Per-GPIO configuration stored in the project and indexed centrally."""

    gpio: int = Field(..., ge=0)
    alias: str = ""
    mode: GpioMode = GpioMode.UNASSIGNED
    initial_state: InitialState = InitialState.FLOATING
    pull: PullMode = PullMode.NONE
    pwm_frequency_hz: int | None = Field(default=None, ge=1, le=40_000_000)
    pwm_resolution_bits: int | None = Field(default=None, ge=1, le=16)
    component_ids: list[str] = Field(default_factory=list)
    block_ids: list[str] = Field(default_factory=list)
    schematic_ref: str | None = None
    notes: str = ""


class ProjectBoardRef(BaseModel):
    board_id: str
    mcu_id: str
    package_id: str
    framework: str = "arduino"


class ProjectComponentInstance(BaseModel):
    id: str
    component_id: str
    name: str
    gpio_bindings: dict[str, int] = Field(default_factory=dict)
    notes: str = ""


class GraphContainer(BaseModel):
    """Canvas-independent logical graph container (Phase 2 structured blocks & typed edges)."""

    id: str
    name: str
    kind: str = Field(..., description="setup, loop, event, interrupt, timer, function")
    nodes: list[BlockNode] = Field(default_factory=list)
    edges: list[GraphEdge] = Field(default_factory=list)


def _default_setup_graph() -> GraphContainer:
    return GraphContainer(
        id="setup",
        name="Setup",
        kind="setup",
        nodes=[
            BlockNode(
                id="setup_entry",
                type="entry.setup",
                position=NodePosition(x=60, y=140),
            )
        ],
    )


def _default_loop_graph() -> GraphContainer:
    return GraphContainer(
        id="loop",
        name="Loop",
        kind="loop",
        nodes=[
            BlockNode(
                id="loop_entry",
                type="entry.loop",
                position=NodePosition(x=60, y=140),
            )
        ],
    )


class ProjectGraphs(BaseModel):
    setup: GraphContainer = Field(default_factory=_default_setup_graph)
    loop: GraphContainer = Field(default_factory=_default_loop_graph)
    events: list[GraphContainer] = Field(default_factory=list)
    interrupts: list[GraphContainer] = Field(default_factory=list)
    timers: list[GraphContainer] = Field(default_factory=list)
    functions: list[GraphContainer] = Field(default_factory=list)


class SchematicNodeKind(str, Enum):
    BOARD = "board"
    COMPONENT = "component"
    POWER_RAIL = "power_rail"
    GND_RAIL = "gnd_rail"


class SchematicNode(BaseModel):
    """Element placed on the integrated electrical schematic canvas."""

    id: str
    kind: SchematicNodeKind
    label: str
    component_instance_id: str | None = None
    voltage_v: float | None = None
    position: NodePosition = Field(default_factory=NodePosition)


class SchematicWire(BaseModel):
    """Electrical connection distinguishing a planned drawing wire from a physically verified wire."""

    id: str
    from_node: str
    from_terminal: str
    to_node: str
    to_terminal: str
    wire_kind: str = Field(default="signal", description="signal, power, gnd")
    net_label: str = ""
    physical_verified: bool = Field(
        default=False,
        description="False = planned in schematic; True = physically wired & verified by user.",
    )
    notes: str = ""


class SchematicModel(BaseModel):
    """Structured schematic representation (Phase 4)."""

    nodes: list[SchematicNode] = Field(default_factory=list)
    wires: list[SchematicWire] = Field(default_factory=list)


class ProjectFeatures(BaseModel):
    """Project-level hardware features that influence validation (e.g., Wi-Fi vs ADC2)."""

    wifi_enabled: bool = False
    bluetooth_enabled: bool = False
    serial_console_enabled: bool = True


class ProjectMetadata(BaseModel):
    name: str = "Novo Projeto ESP32"
    description: str = ""
    author: str = ""
    created_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    updated_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class ProjectModel(BaseModel):
    """Root portable project schema (.espide.json)."""

    schema_version: str = Field(default="1.0.0")
    metadata: ProjectMetadata = Field(default_factory=ProjectMetadata)
    board: ProjectBoardRef
    features: ProjectFeatures = Field(default_factory=ProjectFeatures)
    gpios: dict[str, GpioConfig] = Field(
        default_factory=dict,
        description="Map of stringified logical GPIO number -> GpioConfig.",
    )
    variables: list[ProjectVariable] = Field(default_factory=list)
    components: list[ProjectComponentInstance] = Field(default_factory=list)
    modules: list[str] = Field(default_factory=list)
    graphs: ProjectGraphs = Field(default_factory=ProjectGraphs)
    schematic: SchematicModel = Field(default_factory=SchematicModel)

    def get_gpio_config(self, gpio_number: int) -> GpioConfig | None:
        return self.gpios.get(str(gpio_number))

    def set_gpio_config(self, config: GpioConfig) -> None:
        self.gpios[str(config.gpio)] = config
        self.metadata.updated_at = datetime.now(timezone.utc).isoformat()

    def all_graphs(self) -> list[GraphContainer]:
        return [
            self.graphs.setup,
            self.graphs.loop,
            *self.graphs.events,
            *self.graphs.interrupts,
            *self.graphs.timers,
            *self.graphs.functions,
        ]

    def get_graph(self, graph_id: str) -> GraphContainer | None:
        for graph in self.all_graphs():
            if graph.id == graph_id:
                return graph
        return None

    def get_variable(self, variable_id: str) -> ProjectVariable | None:
        for var in self.variables:
            if var.id == variable_id:
                return var
        return None

    def get_component_instance(self, instance_id: str) -> ProjectComponentInstance | None:
        for comp in self.components:
            if comp.id == instance_id:
                return comp
        return None


class ProjectTreeNode(BaseModel):
    """Node in the PRD Section 5 project tree."""

    id: str
    label: str
    kind: str
    subtitle: str | None = None
    badge: str | None = None
    severity: str | None = Field(default=None, description="error, warning, info, or None")
    target_id: str | None = None
    children: list[ProjectTreeNode] = Field(default_factory=list)
