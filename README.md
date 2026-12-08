# ESP Visual IDE

Ambiente desktop de desenvolvimento visual para sistemas embarcados, orientado à engenharia embarcada com rastreabilidade entre:

`PLACA → PINOS → COMPONENTES → ESQUEMA ELÉTRICO → LÓGICA VISUAL → CÓDIGO-FONTE → FIRMWARE`

## Status Atual — Fase 3 (IR/AST, Geração C++ e Integração PlatformIO)

- **Fase 1 — Fundamentos**:
  - Modelo estruturado e portável (`.espide.json`) independente do canvas visual.
  - Pacotes versionados desacoplados do núcleo (`packages/` + importação por pasta ou `.zip` marcada como `untrusted`).
  - Pacote oficial ESP32 (`espressif.esp32-wroom-32` + `doit.esp32-devkit-v1-30pin` 30 pinos) com pinout SVG interativo e matriz filtrável de GPIOs.
  - Motor de validação de GPIOs em tempo real (input-only, sem pull interno, Flash SPI 6–11, conflito ADC2 + Wi-Fi, DAC, strapping, UART0).
- **Fase 2 — Editor Visual de Blocos (React Flow)**:
  - Biblioteca de blocos por categoria (**Hardware/Referências**, **GPIO**, **Lógica**, **Dados & Variáveis**, **Tempo**, **Comunicação**).
  - Conexões diferenciadas por tipo (`exec`, `data` tipado `int`/`float`/`bool`/`string`/`any`, `gpio_ref`, `component_ref`).
  - Áreas dedicadas para **Setup**, **Loop**, além de **Eventos**, **Interrupções (ISR)**, **Timers** e **Funções**, com validação completa de grafos e compatibilidade de pinos.
- **Fase 3 — Geração de Código e Build (PlatformIO)**:
  - Pipeline `Modelo estruturado → IR/AST → Validação → Gerador C++ → PlatformIO Build/Upload`.
  - Geração reproduzível de `src/main.cpp`, `include/pins.h` e `platformio.ini`, com preservação automática de edições manuais em blocos `USER_CODE_BEGIN/END`.
  - Mapa linha → bloco de origem (`source_block_map`) clicável no visualizador C++ e integrado ao parser de erros do compilador GCC.
  - Exportação de projeto PlatformIO pronto para compilar (`.zip`), compilação/upload via `pio` CLI e Monitor Serial integrado.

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
