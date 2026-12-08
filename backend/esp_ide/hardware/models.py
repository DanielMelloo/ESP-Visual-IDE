"""Pydantic models separating Microcontroller (silicon) data from Board (PCB) data."""

from __future__ import annotations

from enum import Enum
from pydantic import BaseModel, Field

from esp_ide.core.provenance import Provenance


class GpioCapability(str, Enum):
    DIGITAL_IN = "digital_in"
    DIGITAL_OUT = "digital_out"
    PWM = "pwm"
    ADC1 = "adc1"
    ADC2 = "adc2"
    DAC = "dac"
    TOUCH = "touch"
    RTC = "rtc"
    I2C = "i2c"
    SPI = "spi"
    UART = "uart"
    INTERNAL_PULL_UP = "internal_pull_up"
    INTERNAL_PULL_DOWN = "internal_pull_down"
    INTERRUPT = "interrupt"


class GpioRestriction(str, Enum):
    INPUT_ONLY = "input_only"
    FLASH_RESERVED = "flash_reserved"
    STRAPPING = "strapping"
    UART0_CONSOLE = "uart0_console"
    BOOT_GLITCH_PWM = "boot_glitch_pwm"
    NO_INTERNAL_PULL = "no_internal_pull"
    ADC2_WIFI_CONFLICT = "adc2_wifi_conflict"


class ElectricalLimits(BaseModel):
    logic_voltage_v: float = Field(..., description="Nominal logic voltage (e.g., 3.3V).")
    min_input_voltage_v: float = Field(default=-0.3)
    max_input_voltage_v: float = Field(..., description="Absolute max voltage tolerated on GPIO.")
    recommended_gpio_current_ma: float = Field(..., description="Safe continuous current per GPIO.")
    absolute_max_gpio_current_ma: float = Field(..., description="Absolute max source/sink current per GPIO.")
    total_gpio_current_max_ma: float | None = Field(default=None)
    notes: str | None = Field(default=None)


class GpioSpec(BaseModel):
    """Silicon-level specification of a single logical GPIO on an MCU."""

    gpio: int = Field(..., ge=0, description="Logical GPIO number.")
    name: str = Field(..., description="Primary GPIO identifier, e.g., GPIO2.")
    aliases: list[str] = Field(default_factory=list, description="Alternate hardware labels (e.g., ADC2_CH2, HSPIWP).")
    capabilities: list[GpioCapability] = Field(default_factory=list)
    restrictions: list[GpioRestriction] = Field(default_factory=list)
    adc_channel: str | None = None
    dac_channel: str | None = None
    touch_channel: str | None = None
    rtc_gpio: str | None = None
    default_function: str | None = None
    notes: str | None = None


class PeripheralSummary(BaseModel):
    uart_count: int = 0
    spi_count: int = 0
    i2c_count: int = 0
    pwm_channels: int = 0
    adc_resolution_bits: int = 12
    dac_channels: int = 0
    touch_channels: int = 0
    wifi: bool = False
    bluetooth: bool = False


class McuDefinition(BaseModel):
    """Microcontroller definition independent of any development board."""

    schema_version: str = Field(default="1.0.0")
    id: str = Field(..., description="Unique MCU identifier, e.g., espressif.esp32-wroom-32.")
    family: str = Field(..., description="MCU family, e.g., ESP32, ESP32-S3, RP2040, STM32.")
    model: str = Field(..., description="Specific MCU/module model.")
    manufacturer: str = Field(...)
    architecture: str = Field(..., description="CPU architecture, e.g., Xtensa LX6 Dual-Core.")
    clock_mhz: int = Field(...)
    flash_mb: float = Field(...)
    sram_kb: int = Field(...)
    electrical_limits: ElectricalLimits
    peripherals: PeripheralSummary
    gpios: list[GpioSpec] = Field(default_factory=list)
    provenance: Provenance

    def get_gpio(self, gpio_number: int) -> GpioSpec | None:
        for spec in self.gpios:
            if spec.gpio == gpio_number:
                return spec
        return None


class PhysicalPinKind(str, Enum):
    GPIO = "gpio"
    POWER = "power"
    GND = "gnd"
    EN = "en"
    NC = "nc"


class BoardHeaderSide(str, Enum):
    LEFT = "left"
    RIGHT = "right"
    TOP = "top"
    BOTTOM = "bottom"


class PhysicalPin(BaseModel):
    """A single physical header pin on a development board."""

    physical_pin: int = Field(..., ge=1, description="Physical pin number on the board header.")
    side: BoardHeaderSide
    position: int = Field(..., ge=1, description="1-based row position along that header side.")
    label: str = Field(..., description="Silkscreen label printed on the PCB.")
    kind: PhysicalPinKind
    gpio: int | None = Field(default=None, description="Mapped logical GPIO number when kind == gpio.")
    voltage_v: float | None = Field(default=None, description="Voltage for power pins (e.g., 3.3 or 5.0).")
    notes: str | None = None


class OnboardComponent(BaseModel):
    id: str
    name: str
    kind: str = Field(..., description="e.g., led, button, usb_uart_bridge, regulator")
    gpio: int | None = None
    active_low: bool = False
    notes: str | None = None


class PowerCircuit(BaseModel):
    usb_voltage_v: float = 5.0
    vin_min_v: float = 5.0
    vin_max_v: float = 12.0
    regulator: str = Field(...)
    logic_voltage_v: float = 3.3
    max_3v3_output_ma: int | None = None
    notes: str | None = None


class FrameworkSupport(BaseModel):
    framework: str = Field(..., description="e.g., arduino, espidf")
    platformio_platform: str = Field(..., description="e.g., espressif32")
    platformio_board: str = Field(..., description="e.g., esp32doit-devkit-v1")
    supported: bool = True


class BoardDefinition(BaseModel):
    """Development board definition referencing an MCU and adding physical layout & PCB specifics."""

    schema_version: str = Field(default="1.0.0")
    id: str = Field(..., description="Unique board identifier, e.g., doit.esp32-devkit-v1-30pin.")
    manufacturer: str
    model: str
    revision: str = "rev1"
    mcu_id: str = Field(..., description="References McuDefinition.id")
    pin_count: int = Field(..., ge=1)
    description: str = ""
    pins: list[PhysicalPin] = Field(default_factory=list)
    onboard_components: list[OnboardComponent] = Field(default_factory=list)
    reserved_gpios: list[int] = Field(default_factory=list)
    power_circuit: PowerCircuit
    frameworks: list[FrameworkSupport] = Field(default_factory=list)
    pinout_notes: list[str] = Field(default_factory=list)
    provenance: Provenance

    def get_physical_pin_for_gpio(self, gpio_number: int) -> PhysicalPin | None:
        for pin in self.pins:
            if pin.gpio == gpio_number:
                return pin
        return None

    def exposed_gpios(self) -> set[int]:
        return {pin.gpio for pin in self.pins if pin.gpio is not None}
