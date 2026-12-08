"""Component catalog schema supporting terminals, electrical limits, and provenance."""

from __future__ import annotations

from pydantic import BaseModel, Field

from esp_ide.core.provenance import Provenance


class TerminalSpec(BaseModel):
    id: str
    label: str
    kind: str = Field(..., description="e.g., power, gnd, digital, analog, i2c_sda, i2c_scl, pwm")
    polarity: str | None = Field(default=None, description="anode, cathode, positive, negative, or None")
    required: bool = True


class ComponentElectricalLimits(BaseModel):
    min_voltage_v: float | None = None
    max_voltage_v: float | None = None
    nominal_voltage_v: float | None = None
    typical_current_ma: float | None = None
    max_current_ma: float | None = None
    resistance_ohms: float | None = None
    requires_current_limiting_resistor: bool = False
    requires_pull_resistor: str | None = Field(default=None, description="pull_up, pull_down, or None")


class ComponentDefinition(BaseModel):
    schema_version: str = Field(default="1.0.0")
    id: str
    name: str
    manufacturer: str = "Generic"
    model: str = ""
    category: str = Field(..., description="led, button, resistor, sensor, display, relay, motor, comm")
    symbol: str = Field(default="generic", description="SVG symbol key: led, resistor, button, potentiometer, sensor, relay, display, generic")
    description: str = ""
    terminals: list[TerminalSpec] = Field(default_factory=list)
    electrical_limits: ComponentElectricalLimits = Field(default_factory=ComponentElectricalLimits)
    wiring_notes: list[str] = Field(default_factory=list)
    required_libraries: list[str] = Field(default_factory=list)
    provenance: Provenance

    def get_terminal(self, terminal_id: str) -> TerminalSpec | None:
        for t in self.terminals:
            if t.id == terminal_id:
                return t
        return None
