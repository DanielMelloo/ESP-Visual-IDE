# ESP Visual IDE

Ambiente desktop de desenvolvimento visual para sistemas embarcados, orientado à engenharia embarcada com rastreabilidade entre:

`PLACA → PINOS → COMPONENTES → ESQUEMA ELÉTRICO → LÓGICA VISUAL → CÓDIGO-FONTE → FIRMWARE`

## Status Atual — Fase 2 (Editor Visual de Blocos)

- **Fase 1 — Fundamentos**:
  - Modelo estruturado e portável (`.espide.json`) independente do canvas visual.
  - Pacotes versionados desacoplados do núcleo (`packages/` + importação por pasta ou `.zip` marcada como `untrusted`).
  - Pacote oficial ESP32 (`espressif.esp32-wroom-32` + `doit.esp32-devkit-v1-30pin` 30 pinos) com pinout SVG interativo e matriz filtrável de GPIOs.
  - Motor de validação de GPIOs em tempo real (input-only, sem pull interno, Flash SPI 6–11, conflito ADC2 + Wi-Fi, DAC, strapping, UART0).
- **Fase 2 — Editor Visual de Blocos (React Flow)**:
  - Biblioteca de blocos por categoria (**Hardware/Referências**, **GPIO**, **Lógica**, **Dados & Variáveis**, **Tempo**, **Comunicação**).
  - Conexões rigorosamente diferenciadas por tipo (`exec`, `data` tipado `int`/`float`/`bool`/`string`/`any`, `gpio_ref`, `component_ref`).
  - Áreas dedicadas para **Setup**, **Loop**, além de criação de **Eventos**, **Interrupções (ISR)**, **Timers** e **Funções**.
  - Validação completa de grafos no backend: tipos incompatíveis, blocos incompletos, ciclos de dados, escrita em constantes, segurança em ISR e compatibilidade direta de blocos com capacidades dos GPIOs do ESP32.
  - Rastreabilidade bidirecional entre Árvore do Projeto, Pinout, Blocos, Variáveis, Inspector e Diagnósticos clicáveis.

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
