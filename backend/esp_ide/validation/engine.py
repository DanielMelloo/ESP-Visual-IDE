"""Deterministic validation rules for MCU/Board GPIO capabilities, restrictions, and conflicts."""

from __future__ import annotations

from esp_ide.blocks.catalog import BlockCatalog, DEFAULT_BLOCK_CATALOG
from esp_ide.components.registry import ComponentRegistry
from esp_ide.core.provenance import VerificationStatus
from esp_ide.hardware.models import (
    BoardDefinition,
    GpioCapability,
    GpioRestriction,
    McuDefinition,
)
from esp_ide.project.models import GpioMode, InitialState, ProjectModel, PullMode
from esp_ide.validation.graph_validator import validate_graphs
from esp_ide.validation.models import Diagnostic, DiagnosticSeverity, ValidationReport
from esp_ide.validation.schematic_validator import validate_schematic_and_components

OUTPUT_REQUIRING_MODES: set[GpioMode] = {
    GpioMode.DIGITAL_OUT,
    GpioMode.PWM,
    GpioMode.DAC,
    GpioMode.I2C_SDA,
    GpioMode.I2C_SCL,
    GpioMode.SPI_MOSI,
    GpioMode.SPI_SCK,
    GpioMode.SPI_CS,
    GpioMode.UART_TX,
}

INPUT_ONLY_COMPATIBLE_MODES: set[GpioMode] = {
    GpioMode.UNASSIGNED,
    GpioMode.DIGITAL_IN,
    GpioMode.ADC,
    GpioMode.SPI_MISO,
    GpioMode.UART_RX,
    GpioMode.INTERRUPT,
}


def validate_project(
    project: ProjectModel,
    board: BoardDefinition | None,
    mcu: McuDefinition | None,
    component_registry: ComponentRegistry | None = None,
    block_catalog: BlockCatalog = DEFAULT_BLOCK_CATALOG,
) -> ValidationReport:
    """Validate project hardware references and all configured GPIOs against MCU & Board specs."""
    diagnostics: list[Diagnostic] = []

    if board is None:
        diagnostics.append(
            Diagnostic(
                code="ERR_BOARD_NOT_FOUND",
                severity=DiagnosticSeverity.ERROR,
                message=f"Placa '{project.board.board_id}' não encontrada nos pacotes carregados.",
                suggestion="Importe o pacote correspondente ou selecione uma placa disponível.",
                target_kind="board",
                target_id=project.board.board_id,
            )
        )
        return _build_report(diagnostics)

    if mcu is None:
        diagnostics.append(
            Diagnostic(
                code="ERR_MCU_NOT_FOUND",
                severity=DiagnosticSeverity.ERROR,
                message=f"Microcontrolador '{board.mcu_id}' referenciado pela placa não foi encontrado.",
                target_kind="mcu",
                target_id=board.mcu_id,
            )
        )
        return _build_report(diagnostics)

    # Provenance verification notices
    if board.provenance.verification_status != VerificationStatus.CONFIRMED:
        diagnostics.append(
            Diagnostic(
                code="WARN_BOARD_UNVERIFIED",
                severity=DiagnosticSeverity.WARNING,
                message=(
                    f"Os dados da placa '{board.model}' estão marcados como "
                    f"'{board.provenance.verification_status.value}'."
                ),
                suggestion="Verifique o pinout físico com o esquemático da sua revisão de placa.",
                target_kind="board",
                target_id=board.id,
            )
        )

    if mcu.provenance.verification_status != VerificationStatus.CONFIRMED:
        diagnostics.append(
            Diagnostic(
                code="WARN_MCU_UNVERIFIED",
                severity=DiagnosticSeverity.WARNING,
                message=(
                    f"Os dados do MCU '{mcu.model}' estão marcados como "
                    f"'{mcu.provenance.verification_status.value}'."
                ),
                target_kind="mcu",
                target_id=mcu.id,
            )
        )

    exposed_gpios = board.exposed_gpios()
    onboard_by_gpio = {
        comp.gpio: comp for comp in board.onboard_components if comp.gpio is not None
    }

    for gpio_key in sorted(project.gpios.keys(), key=lambda k: int(k)):
        cfg = project.gpios[gpio_key]
        if cfg.mode == GpioMode.UNASSIGNED and cfg.pull == PullMode.NONE:
            continue

        gpio_num = cfg.gpio
        spec = mcu.get_gpio(gpio_num)
        if spec is None:
            diagnostics.append(
                Diagnostic(
                    code="ERR_GPIO_NOT_ON_MCU",
                    severity=DiagnosticSeverity.ERROR,
                    message=f"GPIO{gpio_num} não existe no microcontrolador {mcu.model}.",
                    gpio=gpio_num,
                    target_kind="gpio",
                    target_id=str(gpio_num),
                )
            )
            continue

        if gpio_num not in exposed_gpios:
            diagnostics.append(
                Diagnostic(
                    code="ERR_GPIO_NOT_EXPOSED",
                    severity=DiagnosticSeverity.ERROR,
                    message=f"GPIO{gpio_num} não está exposto nos pinos físicos da placa {board.model}.",
                    suggestion="Escolha um GPIO disponível nos headers desta placa.",
                    gpio=gpio_num,
                    target_kind="gpio",
                    target_id=str(gpio_num),
                )
            )

        restrictions = set(spec.restrictions)
        capabilities = set(spec.capabilities)

        # 1. SPI Flash reserved pins
        if GpioRestriction.FLASH_RESERVED in restrictions or gpio_num in board.reserved_gpios:
            diagnostics.append(
                Diagnostic(
                    code="ERR_GPIO_FLASH_RESERVED",
                    severity=DiagnosticSeverity.ERROR,
                    message=(
                        f"GPIO{gpio_num} é reservado para a memória Flash SPI interna e não deve ser utilizado."
                    ),
                    suggestion="Selecione outro GPIO livre para evitar travamento ou falha de boot.",
                    gpio=gpio_num,
                    target_kind="gpio",
                    target_id=str(gpio_num),
                )
            )

        # 2. Input-only pins used as output
        if GpioRestriction.INPUT_ONLY in restrictions and cfg.mode in OUTPUT_REQUIRING_MODES:
            diagnostics.append(
                Diagnostic(
                    code="ERR_GPIO_INPUT_ONLY",
                    severity=DiagnosticSeverity.ERROR,
                    message=(
                        f"GPIO{gpio_num} é somente entrada (input-only) no {mcu.model} "
                        f"e não suporta o modo '{cfg.mode.value}'."
                    ),
                    suggestion="Use modo 'digital_in', 'adc' ou 'interrupt', ou escolha um GPIO com saída.",
                    gpio=gpio_num,
                    target_kind="gpio",
                    target_id=str(gpio_num),
                )
            )

        # 3. Internal pull-up / pull-down on pins without internal pull resistors
        if cfg.pull == PullMode.PULL_UP and (
            GpioRestriction.NO_INTERNAL_PULL in restrictions
            or GpioCapability.INTERNAL_PULL_UP not in capabilities
        ):
            diagnostics.append(
                Diagnostic(
                    code="ERR_GPIO_NO_INTERNAL_PULL_UP",
                    severity=DiagnosticSeverity.ERROR,
                    message=f"GPIO{gpio_num} não possui resistor de pull-up interno.",
                    suggestion="Desative o pull-up interno e adicione um resistor externo de 10 kΩ no esquema.",
                    gpio=gpio_num,
                    target_kind="gpio",
                    target_id=str(gpio_num),
                )
            )

        if cfg.pull == PullMode.PULL_DOWN and (
            GpioRestriction.NO_INTERNAL_PULL in restrictions
            or GpioCapability.INTERNAL_PULL_DOWN not in capabilities
        ):
            diagnostics.append(
                Diagnostic(
                    code="ERR_GPIO_NO_INTERNAL_PULL_DOWN",
                    severity=DiagnosticSeverity.ERROR,
                    message=f"GPIO{gpio_num} não possui resistor de pull-down interno.",
                    suggestion="Desative o pull-down interno e adicione um resistor externo no esquema.",
                    gpio=gpio_num,
                    target_kind="gpio",
                    target_id=str(gpio_num),
                )
            )

        # 4. Peripheral capability checks
        if cfg.mode == GpioMode.ADC:
            has_adc1 = GpioCapability.ADC1 in capabilities
            has_adc2 = GpioCapability.ADC2 in capabilities
            if not (has_adc1 or has_adc2):
                diagnostics.append(
                    Diagnostic(
                        code="ERR_GPIO_NO_ADC",
                        severity=DiagnosticSeverity.ERROR,
                        message=f"GPIO{gpio_num} não possui canal ADC no {mcu.model}.",
                        suggestion="Utilize um pino com suporte a ADC1 (recomendado quando houver Wi-Fi).",
                        gpio=gpio_num,
                        target_kind="gpio",
                        target_id=str(gpio_num),
                    )
                )
            elif has_adc2 and not has_adc1:
                if project.features.wifi_enabled:
                    diagnostics.append(
                        Diagnostic(
                            code="ERR_GPIO_ADC2_WIFI_CONFLICT",
                            severity=DiagnosticSeverity.ERROR,
                            message=(
                                f"GPIO{gpio_num} usa ADC2 ({spec.adc_channel}), que é incompatível "
                                f"com o Wi-Fi ativado no {mcu.model}."
                            ),
                            suggestion="Mova a leitura analógica para um pino ADC1 (GPIO32–GPIO39).",
                            gpio=gpio_num,
                            target_kind="gpio",
                            target_id=str(gpio_num),
                        )
                    )
                else:
                    diagnostics.append(
                        Diagnostic(
                            code="WARN_GPIO_ADC2_WIFI_CAVEAT",
                            severity=DiagnosticSeverity.WARNING,
                            message=(
                                f"GPIO{gpio_num} usa ADC2 ({spec.adc_channel}): deixará de funcionar se o Wi-Fi for ativado."
                            ),
                            suggestion="Se planeja usar Wi-Fi, prefira pinos ADC1 (GPIO32–GPIO39).",
                            gpio=gpio_num,
                            target_kind="gpio",
                            target_id=str(gpio_num),
                        )
                    )

        if cfg.mode == GpioMode.DAC and GpioCapability.DAC not in capabilities:
            diagnostics.append(
                Diagnostic(
                    code="ERR_GPIO_NO_DAC",
                    severity=DiagnosticSeverity.ERROR,
                    message=f"GPIO{gpio_num} não possui conversor DAC no {mcu.model}.",
                    suggestion="No ESP32, apenas GPIO25 (DAC1) e GPIO26 (DAC2) possuem saída DAC.",
                    gpio=gpio_num,
                    target_kind="gpio",
                    target_id=str(gpio_num),
                )
            )

        if cfg.mode == GpioMode.TOUCH and GpioCapability.TOUCH not in capabilities:
            diagnostics.append(
                Diagnostic(
                    code="ERR_GPIO_NO_TOUCH",
                    severity=DiagnosticSeverity.ERROR,
                    message=f"GPIO{gpio_num} não possui canal capacitivo Touch.",
                    gpio=gpio_num,
                    target_kind="gpio",
                    target_id=str(gpio_num),
                )
            )

        if cfg.mode == GpioMode.PWM and GpioCapability.PWM not in capabilities:
            diagnostics.append(
                Diagnostic(
                    code="ERR_GPIO_NO_PWM",
                    severity=DiagnosticSeverity.ERROR,
                    message=f"GPIO{gpio_num} não suporta saída PWM.",
                    gpio=gpio_num,
                    target_kind="gpio",
                    target_id=str(gpio_num),
                )
            )

        # 5. Strapping pin warnings
        if GpioRestriction.STRAPPING in restrictions and cfg.mode != GpioMode.UNASSIGNED:
            extra = f" ({spec.notes})" if spec.notes else ""
            diagnostics.append(
                Diagnostic(
                    code="WARN_GPIO_STRAPPING",
                    severity=DiagnosticSeverity.WARNING,
                    message=f"GPIO{gpio_num} é um pino de strapping de boot{extra}.",
                    suggestion="Garanta que o circuito externo não force nível lógico inválido durante reset/gravação.",
                    gpio=gpio_num,
                    target_kind="gpio",
                    target_id=str(gpio_num),
                )
            )

        # 6. UART0 USB/Serial console conflict
        if (
            GpioRestriction.UART0_CONSOLE in restrictions
            and project.features.serial_console_enabled
            and cfg.mode != GpioMode.UNASSIGNED
        ):
            diagnostics.append(
                Diagnostic(
                    code="WARN_GPIO_UART0_CONSOLE",
                    severity=DiagnosticSeverity.WARNING,
                    message=(
                        f"GPIO{gpio_num} é usado pela UART0 (USB/Monitor Serial e upload de firmware)."
                    ),
                    suggestion="Evite usar GPIO1/GPIO3 para periféricos gerais se precisar do monitor serial USB.",
                    gpio=gpio_num,
                    target_kind="gpio",
                    target_id=str(gpio_num),
                )
            )

        # 7. Onboard component notice
        if gpio_num in onboard_by_gpio and cfg.mode != GpioMode.UNASSIGNED:
            comp = onboard_by_gpio[gpio_num]
            diagnostics.append(
                Diagnostic(
                    code="INFO_GPIO_ONBOARD_SHARED",
                    severity=DiagnosticSeverity.INFO,
                    message=(
                        f"GPIO{gpio_num} está conectado ao componente onboard '{comp.name}' nesta placa."
                    ),
                    suggestion=comp.notes,
                    gpio=gpio_num,
                    target_kind="gpio",
                    target_id=str(gpio_num),
                )
            )

        # 8. Boot glitch PWM notice
        if GpioRestriction.BOOT_GLITCH_PWM in restrictions and cfg.mode in OUTPUT_REQUIRING_MODES:
            diagnostics.append(
                Diagnostic(
                    code="INFO_GPIO_BOOT_GLITCH",
                    severity=DiagnosticSeverity.INFO,
                    message=f"GPIO{gpio_num} emite sinal PWM/pulso breve durante o boot do ESP32.",
                    suggestion="Evite acionar cargas críticas (ex.: relés de potência) sem proteção neste pino.",
                    gpio=gpio_num,
                    target_kind="gpio",
                    target_id=str(gpio_num),
                )
            )

        # 9. Initial state set on input mode
        if cfg.mode in {GpioMode.DIGITAL_IN, GpioMode.ADC, GpioMode.TOUCH, GpioMode.INTERRUPT} and (
            cfg.initial_state != InitialState.FLOATING
        ):
            diagnostics.append(
                Diagnostic(
                    code="WARN_INITIAL_STATE_ON_INPUT",
                    severity=DiagnosticSeverity.WARNING,
                    message=(
                        f"Estado inicial '{cfg.initial_state.value}' definido em GPIO{gpio_num}, "
                        f"mas o pino está configurado como entrada ('{cfg.mode.value}')."
                    ),
                    suggestion="Use estado inicial 'floating' para pinos de entrada e configure pull-up/pull-down se necessário.",
                    gpio=gpio_num,
                    target_kind="gpio",
                    target_id=str(gpio_num),
                )
            )

    # 10. Validate all visual logic graphs (connections, types, cycles, variables, GPIO capabilities)
    diagnostics.extend(validate_graphs(project, board, mcu, catalog=block_catalog))

    # 11. Validate electrical schematic, components, polarity, voltage/current limits
    diagnostics.extend(
        validate_schematic_and_components(project, board, mcu, component_registry)
    )

    return _build_report(diagnostics)


def _build_report(diagnostics: list[Diagnostic]) -> ValidationReport:
    error_count = sum(1 for d in diagnostics if d.severity == DiagnosticSeverity.ERROR)
    warning_count = sum(1 for d in diagnostics if d.severity == DiagnosticSeverity.WARNING)
    info_count = sum(1 for d in diagnostics if d.severity == DiagnosticSeverity.INFO)
    return ValidationReport(
        valid=(error_count == 0),
        error_count=error_count,
        warning_count=warning_count,
        info_count=info_count,
        diagnostics=diagnostics,
    )
