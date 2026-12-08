# Arquitetura Técnica — ESP Visual IDE

## 1. Princípio Central

Toda informação no projeto mantém rastreabilidade explícita ao longo da cadeia:

`PLACA → PINOS → COMPONENTES → ESQUEMA ELÉTRICO → LÓGICA VISUAL (IR/AST) → CÓDIGO-FONTE → FIRMWARE`

O canvas visual nunca é a fonte de verdade para geração de código: o modelo estruturado do projeto (`.espide.json`) é persistido em formato JSON versionado e independente da UI.

## 2. Separação de Camadas

1. **Interface (`frontend/` + `esp_ide/__main__.py`)**: React + TypeScript servido localmente e embutido em janela desktop via PyWebView.
2. **Modelo do Projeto (`esp_ide/project/`)**: Estado estruturado do projeto, configurações de GPIO, árvore do projeto e serialização portável.
3. **Base de Hardware (`esp_ide/hardware/`)**: Separa explicitamente **Microcontrolador** (capacidades de silício, periféricos, limites) de **Placa** (pinout físico, componentes onboard, regulador, pinos reservados).
4. **Base de Componentes (`esp_ide/components/`)**: Esquema extensível de componentes eletrônicos com terminais, polaridade e limites elétricos.
5. **Pacotes (`esp_ide/packages/` + `packages/`)**: Carregamento dinâmico de pacotes versionados de hardware, componentes e adaptadores sem modificar o núcleo. Pacotes externos entram com `trust_level = "untrusted"`.
6. **Motor de Validação (`esp_ide/validation/`)**: Regras determinísticas sobre pinos, capacidades, restrições de boot/flash, conflitos onboard e limites elétricos.
7. **Adaptadores de Bibliotecas (`esp_ide/adapters/`)**: Contratos para mapear APIs C++ para blocos visuais (Fase 5).
8. **Geração de Código e Build (`esp_ide/codegen/`, `esp_ide/build/`)**: Contratos para IR/AST, gerador C++ e PlatformIO CLI (Fase 3).

## 3. Proveniência e Confiabilidade de Dados

Todo recurso de hardware ou componente registra um objeto `Provenance`:
- `source`: origem textual (ex.: `"Espressif ESP32 Datasheet v4.8"`, `"DOIT ESP32 DEVKIT V1 Pinout"`).
- `source_url`: link de referência quando disponível.
- `version`: versão do dado ou revisão do documento.
- `verification_status`: `"confirmed"` | `"inferred"` | `"unverified"`.
- `notes`: observações sobre revisões ou divergências conhecidas.

## 4. Formato de Pacote Versionado (`package.json`)

```json
{
  "schema_version": "1.0.0",
  "id": "espressif.esp32-devkit-v1",
  "name": "Espressif ESP32 DevKit V1",
  "version": "1.0.0",
  "kind": "hardware",
  "author": "ESP Visual IDE",
  "description": "Pacote oficial com MCU ESP32-WROOM-32 e placa ESP32 DevKit V1 (30 pinos).",
  "compatibility": {
    "ide_version": ">=0.1.0",
    "frameworks": ["arduino"]
  },
  "contents": {
    "mcus": ["mcus/esp32-wroom-32.json"],
    "boards": ["boards/esp32-devkit-v1-30pin.json"],
    "components": [],
    "adapters": []
  }
}
```
