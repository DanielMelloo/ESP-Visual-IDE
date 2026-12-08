# ESP Visual IDE

Ambiente desktop de desenvolvimento visual para sistemas embarcados, orientado à engenharia embarcada com rastreabilidade entre:

`PLACA → PINOS → COMPONENTES → ESQUEMA ELÉTRICO → LÓGICA VISUAL → CÓDIGO-FONTE → FIRMWARE`

## Status Atual — v1.0 Completa (Fases 1 a 5 do PRD)

- **Fase 1 — Fundamentos**: Modelo estruturado `.espide.json`, pacotes versionados desacoplados, pinout SVG interativo, matriz filtrável e validador de GPIOs.
- **Fase 2 — Editor Visual de Blocos (React Flow)**: Blocos tipados (`exec`, `data`, `gpio_ref`, `component_ref`), áreas **Setup/Loop/Eventos/Interrupções/Timers/Funções**, variáveis do projeto e validação completa de grafos e silício.
- **Fase 3 — Geração de Código e Build (PlatformIO)**: Pipeline `Modelo → IR/AST → Validação → C++ → PlatformIO Build/Upload`, preservação de blocos manuais `USER_CODE_BEGIN/END`, mapa linha → bloco, exportação `.zip`, parser de erros GCC e Monitor Serial.
- **Fase 4 — Componentes e Esquema Elétrico Integrado**: Catálogo oficial de componentes eletrônicos com símbolos SVG, distinção explícita entre ligações planejadas (tracejadas) e verificadas fisicamente (sólidas), e validador elétrico por netlist (curto-circuito, 5V em GPIO 3.3V, LED sem resistor/polaridade invertida, sobrecorrente, pull-up).
- **Fase 5 — Ecossistema**:
  - **Adaptadores de Bibliotecas** (`packages/esp-visual-sensor-adapters/`): mapeamento declarativo C++ ↔ blocos na categoria **Módulos** (**DHT22** e **Wi-Fi**) com injeção automática de `#include`, instâncias globais e `lib_deps`.
  - **Suporte Multi-Placa desacoplado do núcleo**: **ESP32 DevKit V1 (30 pinos)**, **ESP32-S3-DevKitC-1** e **NodeMCU 1.0 (ESP8266 ESP-12E)**.
  - **Importador KiCad (`.kicad_sym`)**: extração automática de símbolos e pinos preservando origem e marcação `unverified`/`untrusted` até revisão humana.
  - **Abrir Projetos ESP Existentes**: importe pastas **PlatformIO** (`platformio.ini` + `src/main.cpp`), sketches **Arduino (`.ino`)** ou arquivos `.zip` diretamente para a IDE visual (reconstruindo placa, GPIOs, variáveis e blocos `Setup`/`Loop` com validação imediata).
  - **Exportação comunitária de pacotes (`.zip`)** e geração de pasta PlatformIO no disco diretamente pela interface.

## Projetos de Exemplo Incluídos (`examples/`)

- [examples/esp32-monitor-estufa/](file:///d:/Progs/ESP%20Visual%20Code/examples/esp32-monitor-estufa/): projeto ESP32 completo gerado pelo ESP Visual IDE (`platformio.ini`, `include/pins.h`, `src/main.cpp` e `esp32-monitor-estufa.espide.json`) com DHT22, leitura analógica ADC1 (GPIO32), ventilador PWM (GPIO18) e LED de status (GPIO2).
- [examples/arduino-blink-esp32/arduino-blink-esp32.ino](file:///d:/Progs/ESP%20Visual%20Code/examples/arduino-blink-esp32/arduino-blink-esp32.ino): sketch Arduino puro para testar a abertura de projetos ESP existentes sem `.espide.json`.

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
