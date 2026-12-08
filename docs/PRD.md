# PRD — ESP VISUAL IDE

Versão: 1.0  
Data: 08/12/2026

## 1. VISÃO GERAL

Criar um ambiente desktop de desenvolvimento visual para sistemas embarcados, inicialmente focado em ESP32.

O usuário deverá selecionar uma placa, visualizar seus GPIOs, associar componentes, montar esquemas elétricos, programar a lógica por blocos e gerar firmware C++ compilável.

A interface terá inspiração em editores de nós e sistemas visuais como Blender Blueprint e Node-RED, mas será orientada à engenharia embarcada: hardware, pinos, ligações elétricas, lógica e firmware estarão relacionados no mesmo projeto.

## 2. OBJETIVOS

- Permitir programação visual sem impedir acesso ao C++ gerado.
- Organizar o projeto em torno da placa, dos GPIOs e dos componentes.
- Representar esquemas elétricos e associá-los à lógica do firmware.
- Validar configurações incompatíveis ou potencialmente perigosas.
- Gerar código reproduzível e compilável.
- Integrar compilação, upload e monitor serial.
- Permitir expansão para outras placas e microcontroladores.
- Suportar pacotes de hardware, componentes e bibliotecas criados pela comunidade.

## 3. PLATAFORMA INICIAL

- ESP32 como primeira família.
- Começar com uma placa de referência, como ESP32 DevKit V1.
- Arquitetura preparada para ESP32-S3, ESP8266, RP2040, STM32 e outras famílias.
- Arduino Framework e PlatformIO como primeiro caminho de compilação.

## 4. INTERFACE PRINCIPAL

Layout sugerido:

- **Painel esquerdo**: Árvore do projeto, Placa e microcontrolador, GPIOs, Componentes, Módulos, Funções e eventos.
- **Biblioteca de blocos**: Hardware, GPIO, Lógica, Dados, Tempo, Comunicação, Módulos.
- **Canvas central**: Área de montagem visual, Blocos conectáveis, Organização por grupos e funções, Zoom, pan, seleção múltipla e busca.
- **Inspector**: Propriedades do bloco selecionado, Configuração de GPIO, Propriedades do componente, Parâmetros e documentação.
- **Área inferior**: Mensagens, Avisos e erros, Resultado da compilação, Monitor serial, Diagnóstico.

## 5. ORGANIZAÇÃO DO PROJETO

A árvore do projeto deve apresentar:
- Projeto
- Placa
- Microcontrolador
- GPIOs e configurações
- Componentes associados
- Setup
- Loop
- Eventos
- Interrupções
- Timers
- Funções
- Módulos
- Esquema elétrico

Os GPIOs serão um eixo central de organização e inspeção. Cada GPIO poderá exibir:
- Número lógico e pino físico correspondente
- Modo de operação
- Estado inicial
- Capacidades e restrições
- Componentes associados
- Blocos que utilizam o pino
- Comentários e documentação
- Referência ao esquema elétrico

## 6–18. RESUMO DE REQUISITOS TÉCNICOS E DOMÍNIO

- Editor de blocos com tipos de conexão distintos (execução, dados, referências a GPIOs, referências a componentes/recursos).
- Separação entre dados de microcontrolador e dados de placa, com registro de origem, versão e nível de validação (`confirmed`, `inferred`, `unverified`).
- Pacotes versionados para placas, componentes, bibliotecas e módulos, tratando pacotes externos como não confiáveis até verificação.
- Modelo estruturado do projeto independente do canvas, com fluxo `Editor visual → Modelo estruturado → IR/AST → Validação → Gerador C++ → Build → Upload`.
- Arquitetura em 8 camadas separadas: Interface, Modelo do projeto, Base de hardware, Base de componentes, Motor de validação, Adaptadores de bibliotecas, Gerador de código e Build/Upload.

## 19. ROADMAP

- **Fase 1 — Fundamentos**: Modelo de dados e formato de pacotes; suporte à primeira placa ESP32; cadastro de GPIOs, restrições e pinout; árvore do projeto.
- **Fase 2 — Editor visual**: Canvas e biblioteca de blocos; GPIO, lógica e variáveis; Setup e Loop; validação de conexões e tipos.
- **Fase 3 — Geração e build**: IR/AST; gerador C++; integração PlatformIO; compilação e upload.
- **Fase 4 — Componentes e esquemas**: Catálogo inicial; associação a GPIOs; esquemas simples; verificações elétricas básicas.
- **Fase 5 — Ecossistema**: Adaptadores de bibliotecas; pacotes versionados; importação KiCad; ESP32-S3 e ESP8266; contribuições comunitárias.

## 22. PRINCÍPIO CENTRAL

`PLACA → PINOS → COMPONENTES → ESQUEMA ELÉTRICO → LÓGICA VISUAL → CÓDIGO-FONTE → FIRMWARE`
