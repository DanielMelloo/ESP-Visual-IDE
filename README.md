# ESP Visual IDE

Ambiente desktop de desenvolvimento visual para sistemas embarcados, orientado à engenharia embarcada com rastreabilidade entre:

`PLACA → PINOS → COMPONENTES → ESQUEMA ELÉTRICO → LÓGICA VISUAL → CÓDIGO-FONTE → FIRMWARE`

## Status Atual — Fase 1 (Fundamentos)

- **Modelo estruturado e portável (`.espide.json`)** independente do canvas visual.
- **Pacotes versionados desacoplados do núcleo** (`packages/` + importação de pasta ou `.zip` marcada como `untrusted`).
- **Suporte oficial inicial ao ESP32**:
  - MCU `espressif.esp32-wroom-32` (32 GPIOs catalogados, limites elétricos 3.3V, canais ADC1/ADC2, DAC, Touch, restrições de Flash/Strapping/Input-only).
  - Placa `doit.esp32-devkit-v1-30pin` (pinout físico L1–L15 / R1–R15, LED onboard GPIO2, regulador AMS1117-3.3, CP2102).
- **Motor de validação de GPIOs em tempo real** (input-only, sem pull interno, Flash SPI 6–11, conflito ADC2 + Wi-Fi, DAC, strapping, UART0, componentes onboard).
- **Interface desktop (PyWebView + React + TypeScript)** com Árvore do Projeto completa, Pinout SVG interativo, Matriz de GPIOs, Inspector e Diagnósticos.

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
