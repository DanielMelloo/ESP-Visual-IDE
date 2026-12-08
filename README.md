# ESP Visual IDE

Ambiente desktop de desenvolvimento visual para sistemas embarcados, orientado à engenharia embarcada com rastreabilidade entre:

`PLACA → PINOS → COMPONENTES → ESQUEMA ELÉTRICO → LÓGICA VISUAL → CÓDIGO-FONTE → FIRMWARE`

## Status Atual — Fase 4 (Componentes e Esquema Elétrico Integrado)

- **Fase 1 — Fundamentos**: Modelo estruturado `.espide.json`, pacotes versionados desacoplados, pacote oficial **ESP32 DevKit V1 (30 pinos)**, pinout SVG interativo, matriz filtrável e validador de GPIOs.
- **Fase 2 — Editor Visual de Blocos (React Flow)**: 22 blocos tipados (`exec`, `data`, `gpio_ref`, `component_ref`), áreas **Setup/Loop/Eventos/Interrupções/Timers/Funções**, variáveis do projeto e validação de grafos e capacidades de silício.
- **Fase 3 — Geração de Código e Build (PlatformIO)**: Pipeline `Modelo → IR/AST → Validação → C++ → PlatformIO Build/Upload`, preservação de blocos manuais `USER_CODE_BEGIN/END`, mapa linha → bloco, exportação `.zip`, parser de erros GCC e Monitor Serial.
- **Fase 4 — Componentes e Esquema Elétrico Integrado**:
  - Pacote oficial de componentes (`packages/esp-visual-basic-components/`): LED 5mm, Resistores 220Ω/10kΩ, Botão Tátil, Potenciômetro 10kΩ, DHT22, Relé 5V e Display OLED SSD1306 I2C.
  - Editor de Esquema Elétrico com símbolos SVG, associação a GPIOs e propagação automática de `required_libraries` para `lib_deps` no `platformio.ini`.
  - Distinção explícita entre **ligação planejada (tracejada)** e **conexão fisicamente verificada na bancada (sólida)**.
  - Validador elétrico baseado em netlist: curto-circuito, conflito de barramentos, sobretensão em GPIO (> 3.6V), LED sem resistor ou com polaridade invertida, sobretensão/subtensão em componentes, sobrecorrente em GPIO e botão sem pull-up/down.

## Como Executar

### 1. Instalar dependências do Backend (Python 3.11+)

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e "./backend[dev]"
```

### 2. Compilar o Frontend (React + TypeScript)

```powershell
cd frontend
npm install
npm run build
cd ..
```

### 3. Abrir o Aplicativo Desktop (PyWebView)

```powershell
.\.venv\Scripts\python.exe -m esp_ide
```

Para abrir apenas no navegador (modo servidor local):

```powershell
.\.venv\Scripts\python.exe -m esp_ide --web
```

### 4. Rodar Testes Automatizados

```powershell
.\.venv\Scripts\pytest.exe backend/tests -v
```
