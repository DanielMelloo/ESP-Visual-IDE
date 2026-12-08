"""Built-in Phase 2 block catalog covering Entry, GPIO, Logic, Data/Variables, Time, and Comm."""

from __future__ import annotations

from esp_ide.blocks.models import (
    BlockCategory,
    BlockDefinition,
    DataType,
    PortDefinition,
    PortDirection,
    PortKind,
    PropertyDefinition,
    PropertyOption,
)


def _exec_in(port_id: str = "exec_in", label: str = "Exec") -> PortDefinition:
    return PortDefinition(
        id=port_id,
        label=label,
        direction=PortDirection.INPUT,
        kind=PortKind.EXEC,
        multiple=True,
    )


def _exec_out(port_id: str = "exec_out", label: str = "Próximo") -> PortDefinition:
    return PortDefinition(
        id=port_id,
        label=label,
        direction=PortDirection.OUTPUT,
        kind=PortKind.EXEC,
        multiple=False,
    )


def _data_in(
    port_id: str,
    label: str,
    data_type: DataType,
    required: bool = False,
) -> PortDefinition:
    return PortDefinition(
        id=port_id,
        label=label,
        direction=PortDirection.INPUT,
        kind=PortKind.DATA,
        data_type=data_type,
        required=required,
        multiple=False,
    )


def _data_out(port_id: str, label: str, data_type: DataType) -> PortDefinition:
    return PortDefinition(
        id=port_id,
        label=label,
        direction=PortDirection.OUTPUT,
        kind=PortKind.DATA,
        data_type=data_type,
        multiple=True,
    )


def _gpio_in(port_id: str = "gpio", label: str = "GPIO", required: bool = False) -> PortDefinition:
    return PortDefinition(
        id=port_id,
        label=label,
        direction=PortDirection.INPUT,
        kind=PortKind.GPIO_REF,
        required=required,
        multiple=False,
    )


def _gpio_out(port_id: str = "gpio", label: str = "GPIO") -> PortDefinition:
    return PortDefinition(
        id=port_id,
        label=label,
        direction=PortDirection.OUTPUT,
        kind=PortKind.GPIO_REF,
        multiple=True,
    )


BUILTIN_BLOCKS: list[BlockDefinition] = [
    # --- ENTRY POINTS ---
    BlockDefinition(
        type="entry.setup",
        title="Início Setup",
        category=BlockCategory.ENTRY,
        description="Ponto de entrada executado uma única vez na inicialização do firmware (void setup()).",
        singleton_in_graph=True,
        allowed_graphs=["setup"],
        ports=[_exec_out("exec_out", "Iniciar")],
    ),
    BlockDefinition(
        type="entry.loop",
        title="Início Loop",
        category=BlockCategory.ENTRY,
        description="Ponto de entrada cíclico principal do firmware (void loop()).",
        singleton_in_graph=True,
        allowed_graphs=["loop"],
        ports=[_exec_out("exec_out", "Executar")],
    ),
    # --- HARDWARE / GPIO & COMPONENT REFERENCES ---
    BlockDefinition(
        type="hardware.onboard_led_set",
        title="LED Interno (Ligar/Desligar)",
        category=BlockCategory.HARDWARE,
        description="Liga ou desliga diretamente o LED interno (onboard) da placa selecionada (ex.: GPIO2 no ESP32 DevKit V1, respeitando polaridade ativo-baixo no NodeMCU).",
        required_gpio_capability="digital_out",
        ports=[
            _exec_in(),
            _data_in("state", "Ligado (bool)", DataType.BOOL, required=False),
            _exec_out(),
        ],
        properties=[
            PropertyDefinition(
                key="state",
                label="Estado do LED Interno",
                kind="select",
                default="ON",
                options=[
                    PropertyOption(value="ON", label="LIGADO (ON)"),
                    PropertyOption(value="OFF", label="DESLIGADO (OFF)"),
                ],
                help_text="Acende ou apaga o LED onboard automaticamente no pino correto da placa.",
            )
        ],
    ),
    BlockDefinition(
        type="hardware.onboard_led_ref",
        title="Referência: LED Interno",
        category=BlockCategory.HARDWARE,
        description="Fornece a referência de GPIO (gpio_ref) do LED interno (onboard) da placa atual para conectar em Escrever Digital ou PWM.",
        ports=[_gpio_out("gpio", "LED Interno")],
        properties=[],
    ),
    BlockDefinition(
        type="hardware.gpio_ref",
        title="Referência de GPIO",
        category=BlockCategory.HARDWARE,
        description="Fornece uma referência tipada (gpio_ref) para um pino físico/lógico da placa selecionada.",
        ports=[_gpio_out("gpio", "Pino GPIO")],
        properties=[
            PropertyDefinition(
                key="gpio",
                label="Pino GPIO",
                kind="gpio",
                default=2,
                required=True,
                help_text="Pino lógico da placa que será referenciado por outros blocos.",
            )
        ],
    ),
    BlockDefinition(
        type="hardware.component_ref",
        title="Referência de Componente",
        category=BlockCategory.HARDWARE,
        description="Fornece uma referência tipada (component_ref) para um componente físico associado no projeto/esquema.",
        ports=[
            PortDefinition(
                id="component",
                label="Componente",
                direction=PortDirection.OUTPUT,
                kind=PortKind.COMPONENT_REF,
                multiple=True,
            )
        ],
        properties=[
            PropertyDefinition(
                key="component_instance_id",
                label="Instância de Componente",
                kind="string",
                default="",
                required=True,
                help_text="ID da instância do componente no projeto (ex.: comp_led1).",
            )
        ],
    ),
    # --- GPIO BLOCKS ---
    BlockDefinition(
        type="gpio.configure",
        title="Configurar GPIO",
        category=BlockCategory.GPIO,
        description="Configura o modo (entrada/saída/pull) de um pino GPIO (pinMode).",
        ports=[
            _exec_in(),
            _gpio_in("gpio", "GPIO"),
            _exec_out(),
        ],
        properties=[
            PropertyDefinition(key="gpio", label="GPIO (fallback)", kind="gpio", default=None),
            PropertyDefinition(
                key="mode",
                label="Modo",
                kind="select",
                default="digital_out",
                options=[
                    PropertyOption(value="digital_out", label="OUTPUT (Saída Digital)"),
                    PropertyOption(value="digital_in", label="INPUT (Entrada Digital)"),
                    PropertyOption(value="digital_in_pullup", label="INPUT_PULLUP"),
                    PropertyOption(value="digital_in_pulldown", label="INPUT_PULLDOWN"),
                ],
            ),
        ],
    ),
    BlockDefinition(
        type="gpio.digital_write",
        title="Escrever Digital",
        category=BlockCategory.GPIO,
        description="Define o nível lógico (HIGH/LOW) de um pino GPIO de saída (digitalWrite).",
        required_gpio_capability="digital_out",
        ports=[
            _exec_in(),
            _gpio_in("gpio", "GPIO"),
            _data_in("level", "Nível (bool)", DataType.BOOL, required=False),
            _exec_out(),
        ],
        properties=[
            PropertyDefinition(key="gpio", label="GPIO (fallback)", kind="gpio", default=None),
            PropertyDefinition(
                key="level",
                label="Nível padrão",
                kind="select",
                default="HIGH",
                options=[
                    PropertyOption(value="HIGH", label="HIGH (3.3V / true)"),
                    PropertyOption(value="LOW", label="LOW (0V / false)"),
                ],
            ),
        ],
    ),
    BlockDefinition(
        type="gpio.digital_read",
        title="Ler Digital",
        category=BlockCategory.GPIO,
        description="Lê o nível lógico (HIGH/LOW) de um pino GPIO (digitalRead).",
        required_gpio_capability="digital_in",
        ports=[
            _gpio_in("gpio", "GPIO"),
            _data_out("value", "Estado (bool)", DataType.BOOL),
        ],
        properties=[
            PropertyDefinition(key="gpio", label="GPIO (fallback)", kind="gpio", default=None),
        ],
    ),
    BlockDefinition(
        type="gpio.pwm_write",
        title="Escrever PWM",
        category=BlockCategory.GPIO,
        description="Escreve um ciclo de trabalho PWM (0–255 ou resolução configurada) em um GPIO compatível.",
        required_gpio_capability="pwm",
        ports=[
            _exec_in(),
            _gpio_in("gpio", "GPIO"),
            _data_in("duty", "Duty (int)", DataType.INT, required=False),
            _exec_out(),
        ],
        properties=[
            PropertyDefinition(key="gpio", label="GPIO (fallback)", kind="gpio", default=None),
            PropertyDefinition(
                key="duty",
                label="Duty padrão (0–255)",
                kind="number",
                default=128,
                min_value=0,
                max_value=65535,
            ),
            PropertyDefinition(
                key="frequency_hz",
                label="Frequência (Hz)",
                kind="number",
                default=5000,
                min_value=1,
                max_value=40000000,
            ),
        ],
    ),
    BlockDefinition(
        type="gpio.analog_read",
        title="Ler Analógico (ADC)",
        category=BlockCategory.GPIO,
        description="Lê o valor analógico (0–4095 em 12 bits) de um pino com canal ADC.",
        required_gpio_capability="adc",
        ports=[
            _gpio_in("gpio", "GPIO"),
            _data_out("value", "Valor (int)", DataType.INT),
        ],
        properties=[
            PropertyDefinition(key="gpio", label="GPIO (fallback)", kind="gpio", default=None),
        ],
    ),
    BlockDefinition(
        type="gpio.dac_write",
        title="Escrever Analógico (DAC)",
        category=BlockCategory.GPIO,
        description="Escreve uma tensão analógica verdadeira (0–255) em um pino DAC (GPIO25/26 no ESP32).",
        required_gpio_capability="dac",
        ports=[
            _exec_in(),
            _gpio_in("gpio", "GPIO"),
            _data_in("value", "Valor (0–255)", DataType.INT, required=False),
            _exec_out(),
        ],
        properties=[
            PropertyDefinition(key="gpio", label="GPIO (fallback)", kind="gpio", default=None),
            PropertyDefinition(
                key="value",
                label="Valor padrão (0–255)",
                kind="number",
                default=128,
                min_value=0,
                max_value=255,
            ),
        ],
    ),
    # --- LOGIC BLOCKS ---
    BlockDefinition(
        type="logic.if_else",
        title="Se / Senão (If)",
        category=BlockCategory.LOGIC,
        description="Desvia o fluxo de execução conforme uma condição booleana.",
        ports=[
            _exec_in(),
            _data_in("condition", "Condição (bool)", DataType.BOOL, required=True),
            _exec_out("exec_true", "Verdadeiro"),
            _exec_out("exec_false", "Falso"),
        ],
    ),
    BlockDefinition(
        type="logic.compare",
        title="Comparar",
        category=BlockCategory.LOGIC,
        description="Compara dois valores numéricos e retorna um booleano.",
        ports=[
            _data_in("a", "A (float)", DataType.FLOAT, required=True),
            _data_in("b", "B (float)", DataType.FLOAT, required=False),
            _data_out("result", "Resultado (bool)", DataType.BOOL),
        ],
        properties=[
            PropertyDefinition(
                key="operator",
                label="Operador",
                kind="select",
                default="==",
                options=[
                    PropertyOption(value="==", label="Igual (==)"),
                    PropertyOption(value="!=", label="Diferente (!=)"),
                    PropertyOption(value=">", label="Maior (>)"),
                    PropertyOption(value=">=", label="Maior ou igual (>=)"),
                    PropertyOption(value="<", label="Menor (<)"),
                    PropertyOption(value="<=", label="Menor ou igual (<=)"),
                ],
            ),
            PropertyDefinition(key="b_literal", label="Valor B padrão", kind="number", default=0),
        ],
    ),
    BlockDefinition(
        type="logic.boolean_op",
        title="Operação Booleana",
        category=BlockCategory.LOGIC,
        description="Executa operação lógica AND, OR, XOR ou NOT.",
        ports=[
            _data_in("a", "A (bool)", DataType.BOOL, required=True),
            _data_in("b", "B (bool)", DataType.BOOL, required=False),
            _data_out("result", "Resultado (bool)", DataType.BOOL),
        ],
        properties=[
            PropertyDefinition(
                key="operator",
                label="Operador",
                kind="select",
                default="AND",
                options=[
                    PropertyOption(value="AND", label="E (&&)"),
                    PropertyOption(value="OR", label="OU (||)"),
                    PropertyOption(value="XOR", label="OU Exclusivo (^)"),
                    PropertyOption(value="NOT", label="NÃO (!A)"),
                ],
            )
        ],
    ),
    BlockDefinition(
        type="logic.repeat",
        title="Repetir N vezes",
        category=BlockCategory.LOGIC,
        description="Executa o corpo do laço um número fixo de iterações e continua no fluxo final.",
        ports=[
            _exec_in(),
            _data_in("count", "Repetições (int)", DataType.INT, required=False),
            _exec_out("exec_body", "Corpo"),
            _exec_out("exec_done", "Concluído"),
            _data_out("index", "Índice (int)", DataType.INT),
        ],
        properties=[
            PropertyDefinition(
                key="count",
                label="Contagem padrão",
                kind="number",
                default=5,
                min_value=1,
                max_value=10000,
            )
        ],
    ),
    BlockDefinition(
        type="logic.call_function",
        title="Chamar Função",
        category=BlockCategory.LOGIC,
        description="Executa uma função do projeto ou módulo C++ (ex.: inicializarHardware(), tratarRede()).",
        ports=[_exec_in(), _exec_out()],
        properties=[
            PropertyDefinition(
                key="function_name",
                label="Nome da função",
                kind="string",
                default="minhaFuncao",
                required=True,
            ),
            PropertyDefinition(
                key="args",
                label="Argumentos (opcional)",
                kind="string",
                default="",
            ),
            PropertyDefinition(
                key="target_graph_id",
                label="Grafo vinculado (opcional)",
                kind="string",
                default="",
            ),
        ],
    ),
    BlockDefinition(
        type="logic.cpp_block",
        title="Bloco C++ Customizado",
        category=BlockCategory.LOGIC,
        description="Preserva um trecho ou condicional C++ nativo importado de projeto existente dentro do fluxo visual.",
        ports=[_exec_in(), _exec_out()],
        properties=[
            PropertyDefinition(
                key="summary",
                label="Resumo",
                kind="string",
                default="Código C++",
            ),
            PropertyDefinition(
                key="code",
                label="Código C++",
                kind="string",
                default="",
                required=True,
            ),
        ],
    ),
    # --- DATA & VARIABLES ---
    BlockDefinition(
        type="data.var_get",
        title="Ler Variável",
        category=BlockCategory.DATA,
        description="Lê o valor atual de uma variável declarada no projeto.",
        ports=[_data_out("value", "Valor", DataType.ANY)],
        properties=[
            PropertyDefinition(
                key="variable_id",
                label="Variável",
                kind="variable",
                default="",
                required=True,
            )
        ],
    ),
    BlockDefinition(
        type="data.var_set",
        title="Definir Variável",
        category=BlockCategory.DATA,
        description="Atribui um novo valor a uma variável do projeto.",
        ports=[
            _exec_in(),
            _data_in("value", "Valor", DataType.ANY, required=True),
            _exec_out(),
        ],
        properties=[
            PropertyDefinition(
                key="variable_id",
                label="Variável",
                kind="variable",
                default="",
                required=True,
            )
        ],
    ),
    BlockDefinition(
        type="data.const_number",
        title="Constante Numérica",
        category=BlockCategory.DATA,
        description="Fornece um valor numérico constante (int ou float).",
        ports=[_data_out("value", "Número", DataType.FLOAT)],
        properties=[
            PropertyDefinition(key="value", label="Valor", kind="number", default=0),
            PropertyDefinition(
                key="as_int",
                label="Tratar como inteiro (int)",
                kind="boolean",
                default=True,
            ),
        ],
    ),
    BlockDefinition(
        type="data.const_bool",
        title="Constante Booleana",
        category=BlockCategory.DATA,
        description="Fornece um valor lógico verdadeiro (true) ou falso (false).",
        ports=[_data_out("value", "Booleano", DataType.BOOL)],
        properties=[
            PropertyDefinition(key="value", label="Valor lógico", kind="boolean", default=True)
        ],
    ),
    BlockDefinition(
        type="data.const_string",
        title="Constante Texto",
        category=BlockCategory.DATA,
        description="Fornece uma string literal.",
        ports=[_data_out("value", "Texto", DataType.STRING)],
        properties=[
            PropertyDefinition(key="value", label="Texto", kind="string", default="Olá ESP32")
        ],
    ),
    BlockDefinition(
        type="data.math",
        title="Operação Matemática",
        category=BlockCategory.DATA,
        description="Calcula soma, subtração, multiplicação, divisão ou módulo.",
        ports=[
            _data_in("a", "A (float)", DataType.FLOAT, required=True),
            _data_in("b", "B (float)", DataType.FLOAT, required=False),
            _data_out("result", "Resultado (float)", DataType.FLOAT),
        ],
        properties=[
            PropertyDefinition(
                key="operator",
                label="Operação",
                kind="select",
                default="+",
                options=[
                    PropertyOption(value="+", label="Somar (+)"),
                    PropertyOption(value="-", label="Subtrair (-)"),
                    PropertyOption(value="*", label="Multiplicar (*)"),
                    PropertyOption(value="/", label="Dividir (/)"),
                    PropertyOption(value="%", label="Módulo (%)"),
                ],
            ),
            PropertyDefinition(key="b_literal", label="Valor B padrão", kind="number", default=1),
        ],
    ),
    # --- TIME ---
    BlockDefinition(
        type="time.delay",
        title="Delay (ms)",
        category=BlockCategory.TIME,
        description="Aguarda o tempo especificado em milissegundos (bloqueante; inseguro em interrupções).",
        isr_safe=False,
        ports=[
            _exec_in(),
            _data_in("ms", "Duração (ms)", DataType.INT, required=False),
            _exec_out(),
        ],
        properties=[
            PropertyDefinition(
                key="ms",
                label="Milissegundos padrão",
                kind="number",
                default=500,
                min_value=1,
                max_value=3600000,
            )
        ],
    ),
    BlockDefinition(
        type="time.millis",
        title="Tempo Decorrido (millis)",
        category=BlockCategory.TIME,
        description="Retorna o número de milissegundos desde o boot do microcontrolador.",
        ports=[_data_out("ms", "Millis (int)", DataType.INT)],
    ),
    # --- COMMUNICATION ---
    BlockDefinition(
        type="comm.serial_begin",
        title="Iniciar Serial",
        category=BlockCategory.COMMUNICATION,
        description="Inicializa a porta Serial USB (Serial.begin).",
        isr_safe=False,
        ports=[_exec_in(), _exec_out()],
        properties=[
            PropertyDefinition(
                key="baud_rate",
                label="Baud Rate",
                kind="select",
                default="115200",
                options=[
                    PropertyOption(value="9600", label="9600 bps"),
                    PropertyOption(value="57600", label="57600 bps"),
                    PropertyOption(value="115200", label="115200 bps (padrão ESP32)"),
                    PropertyOption(value="921600", label="921600 bps"),
                ],
            )
        ],
    ),
    BlockDefinition(
        type="comm.serial_print",
        title="Imprimir na Serial",
        category=BlockCategory.COMMUNICATION,
        description="Envia uma mensagem ou valor para o Monitor Serial (Serial.println).",
        isr_safe=False,
        ports=[
            _exec_in(),
            _data_in("message", "Mensagem (any)", DataType.ANY, required=False),
            _exec_out(),
        ],
        properties=[
            PropertyDefinition(
                key="text",
                label="Texto padrão",
                kind="string",
                default="ESP32 pronto",
            ),
            PropertyDefinition(
                key="newline",
                label="Quebra de linha (println)",
                kind="boolean",
                default=True,
            ),
        ],
    ),
]


class BlockCatalog:
    """Lookup registry for all available visual block definitions."""

    def __init__(self, blocks: list[BlockDefinition] | None = None) -> None:
        self._blocks: dict[str, BlockDefinition] = {}
        for blk in blocks if blocks is not None else BUILTIN_BLOCKS:
            self._blocks[blk.type] = blk

    def list_blocks(self) -> list[BlockDefinition]:
        return list(self._blocks.values())

    def get(self, block_type: str) -> BlockDefinition | None:
        return self._blocks.get(block_type)

    def register(self, block: BlockDefinition) -> None:
        self._blocks[block.type] = block


DEFAULT_BLOCK_CATALOG = BlockCatalog()
