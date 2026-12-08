import React, { useEffect, useState } from "react";
import {
  AlertTriangle,
  Blocks,
  Box,
  Cable,
  CheckCircle2,
  Cpu,
  Info,
  PanelRightClose,
  PanelRightOpen,
  ShieldCheck,
  Trash2,
  Variable,
  XCircle,
} from "lucide-react";
import type {
  BlockDefinition,
  BlockNode,
  ComponentDefinition,
  DataType,
  GpioConfig,
  GpioMode,
  GraphContainer,
  InitialState,
  Provenance,
  PullMode,
  SelectionTarget,
  WorkspaceSnapshot,
} from "../types/ide";

interface InspectorPanelProps {
  workspace: WorkspaceSnapshot;
  catalog: BlockDefinition[];
  componentsCatalog: ComponentDefinition[];
  selection: SelectionTarget;
  collapsed: boolean;
  onToggleCollapse: () => void;
  onUpdateGpio: (gpio: number, patch: Partial<GpioConfig>) => Promise<void>;
  onUpdateProject: (patch: {
    name?: string;
    description?: string;
    author?: string;
    features?: WorkspaceSnapshot["project"]["features"];
  }) => Promise<void>;
  onUpdateBlock: (graphId: string, nodeId: string, patch: Partial<BlockNode>) => Promise<void>;
  onDeleteBlock: (graphId: string, nodeId: string) => Promise<void>;
  onUpdateVariable: (
    variableId: string,
    patch: {
      name?: string;
      data_type?: DataType;
      initial_value?: unknown;
      is_const?: boolean;
      notes?: string;
    }
  ) => Promise<void>;
  onDeleteVariable: (variableId: string) => Promise<void>;
  onUpdateComponent: (
    instanceId: string,
    patch: { name?: string; gpio_bindings?: Record<string, number>; notes?: string }
  ) => Promise<void>;
  onDeleteComponent: (instanceId: string) => Promise<void>;
  onUpdateWire: (
    wireId: string,
    patch: { physical_verified?: boolean; net_label?: string; wire_kind?: string; notes?: string }
  ) => Promise<void>;
  onFocusBlock: (graphId: string, nodeId?: string) => void;
  onOpenSchematic: (componentInstanceId?: string) => void;
}

const GPIO_MODES: Array<{ value: GpioMode; label: string }> = [
  { value: "unassigned", label: "Não atribuído (livre)" },
  { value: "digital_out", label: "Saída Digital (OUTPUT)" },
  { value: "digital_in", label: "Entrada Digital (INPUT)" },
  { value: "pwm", label: "PWM (LEDC)" },
  { value: "adc", label: "Entrada Analógica (ADC)" },
  { value: "dac", label: "Saída Analógica (DAC)" },
  { value: "touch", label: "Sensor Capacitivo (Touch)" },
  { value: "interrupt", label: "Interrupção Externa (ISR)" },
  { value: "i2c_sda", label: "I2C SDA" },
  { value: "i2c_scl", label: "I2C SCL" },
  { value: "spi_mosi", label: "SPI MOSI" },
  { value: "spi_miso", label: "SPI MISO" },
  { value: "spi_sck", label: "SPI SCK" },
  { value: "spi_cs", label: "SPI CS" },
  { value: "uart_tx", label: "UART TX" },
  { value: "uart_rx", label: "UART RX" },
];

const ProvenanceCard: React.FC<{ provenance: Provenance }> = ({ provenance }) => (
  <div className="inspector-card">
    <div className="card-title">
      <ShieldCheck size={14} />
      <span>Proveniência e Validação</span>
    </div>
    <div className="kv-row">
      <span>Status</span>
      <span className={`verif-badge verif-${provenance.verification_status}`}>
        {provenance.verification_status}
      </span>
    </div>
    <div className="kv-row">
      <span>Origem</span>
      <span className="kv-val">{provenance.source}</span>
    </div>
    <div className="kv-row">
      <span>Versão</span>
      <span className="mono">{provenance.version}</span>
    </div>
    {provenance.notes && <p className="card-note">{provenance.notes}</p>}
  </div>
);

function findGraph(workspace: WorkspaceSnapshot, graphId: string): GraphContainer | undefined {
  const g = workspace.project.graphs;
  return [g.setup, g.loop, ...g.events, ...g.interrupts, ...g.timers, ...g.functions].find(
    (item) => item.id === graphId
  );
}

export const InspectorPanel: React.FC<InspectorPanelProps> = ({
  workspace,
  catalog,
  componentsCatalog,
  selection,
  collapsed,
  onToggleCollapse,
  onUpdateGpio,
  onUpdateProject,
  onUpdateBlock,
  onDeleteBlock,
  onUpdateVariable,
  onDeleteVariable,
  onUpdateComponent,
  onDeleteComponent,
  onUpdateWire,
  onFocusBlock,
  onOpenSchematic,
}) => {
  const { project, board, mcu, validation } = workspace;

  const selectedGpio = selection.kind === "gpio" ? selection.gpio : null;
  const currentGpioCfg: GpioConfig | null =
    selectedGpio !== null
      ? project.gpios[String(selectedGpio)] ?? {
          gpio: selectedGpio,
          alias: "",
          mode: "unassigned",
          initial_state: "floating",
          pull: "none",
          component_ids: [],
          block_ids: [],
          notes: "",
        }
      : null;

  const [aliasDraft, setAliasDraft] = useState("");
  const [notesDraft, setNotesDraft] = useState("");
  const [projName, setProjName] = useState(project.metadata.name);
  const [projDesc, setProjDesc] = useState(project.metadata.description);

  useEffect(() => {
    if (currentGpioCfg) {
      setAliasDraft(currentGpioCfg.alias);
      setNotesDraft(currentGpioCfg.notes);
    }
  }, [selectedGpio, currentGpioCfg?.alias, currentGpioCfg?.notes]);

  useEffect(() => {
    setProjName(project.metadata.name);
    setProjDesc(project.metadata.description);
  }, [project.metadata.name, project.metadata.description]);

  if (collapsed) {
    return (
      <aside className="panel panel-right panel-collapsed-rail">
        <button
          className="icon-btn"
          onClick={onToggleCollapse}
          title="Expandir Inspector"
        >
          <PanelRightOpen size={15} />
        </button>
        <button
          className="collapsed-rail-label"
          onClick={onToggleCollapse}
          title="Expandir Inspector"
        >
          INSPECTOR
        </button>
      </aside>
    );
  }

  return (
    <aside className="panel panel-right">
      <div className="panel-header">
        <span>INSPECTOR</span>
        <div className="panel-header-actions">
          <span className="header-sub">{selection.kind.toUpperCase()}</span>
          <button
            className="icon-btn"
            onClick={onToggleCollapse}
            title="Recolher Inspector"
          >
            <PanelRightClose size={14} />
          </button>
        </div>
      </div>

      <div className="panel-scroll inspector-body">
        {selection.kind === "gpio" && selectedGpio !== null && currentGpioCfg && (() => {
          const spec = mcu?.gpios.find((g) => g.gpio === selectedGpio);
          const phys = board?.pins.find((p) => p.gpio === selectedGpio);
          const diags = validation.diagnostics.filter((d) => d.gpio === selectedGpio);

          return (
            <>
              <div className="inspector-hero">
                <div className="hero-title">
                  <Cpu size={16} />
                  <span>GPIO{selectedGpio}</span>
                </div>
                <span className="mono muted">
                  {phys ? `Pino físico P${phys.physical_pin} (${phys.label})` : "Não exposto na placa"}
                </span>
              </div>

              {diags.length > 0 && (
                <div className="inspector-card">
                  <div className="card-title">Diagnósticos do Pino</div>
                  <div className="diag-stack">
                    {diags.map((d, i) => (
                      <div key={`${d.code}-${i}`} className={`mini-diag sev-${d.severity}`}>
                        <div className="mini-diag-head">
                          {d.severity === "error" ? (
                            <XCircle size={13} />
                          ) : d.severity === "warning" ? (
                            <AlertTriangle size={13} />
                          ) : (
                            <Info size={13} />
                          )}
                          <span className="mono">{d.code}</span>
                        </div>
                        <p>{d.message}</p>
                        {d.suggestion && <small>{d.suggestion}</small>}
                      </div>
                    ))}
                  </div>
                </div>
              )}

              <div className="inspector-card">
                <div className="card-title">Configuração do GPIO</div>

                <label className="field">
                  <span>Apelido / Nome simbólico</span>
                  <input
                    type="text"
                    value={aliasDraft}
                    placeholder="ex.: LED_STATUS, BOTAO_START"
                    onChange={(e) => setAliasDraft(e.target.value)}
                    onBlur={() => {
                      if (aliasDraft !== currentGpioCfg.alias) {
                        void onUpdateGpio(selectedGpio, { alias: aliasDraft });
                      }
                    }}
                  />
                </label>

                <label className="field">
                  <span>Modo de operação</span>
                  <select
                    value={currentGpioCfg.mode}
                    onChange={(e) =>
                      void onUpdateGpio(selectedGpio, {
                        mode: e.target.value as GpioMode,
                      })
                    }
                  >
                    {GPIO_MODES.map((m) => (
                      <option key={m.value} value={m.value}>
                        {m.label}
                      </option>
                    ))}
                  </select>
                </label>

                <div className="field-grid">
                  <label className="field">
                    <span>Estado inicial</span>
                    <select
                      value={currentGpioCfg.initial_state}
                      onChange={(e) =>
                        void onUpdateGpio(selectedGpio, {
                          initial_state: e.target.value as InitialState,
                        })
                      }
                    >
                      <option value="floating">Floating</option>
                      <option value="low">LOW (0V)</option>
                      <option value="high">HIGH (3.3V)</option>
                    </select>
                  </label>

                  <label className="field">
                    <span>Resistor interno</span>
                    <select
                      value={currentGpioCfg.pull}
                      onChange={(e) =>
                        void onUpdateGpio(selectedGpio, {
                          pull: e.target.value as PullMode,
                        })
                      }
                    >
                      <option value="none">Nenhum</option>
                      <option value="pull_up">Pull-Up interno</option>
                      <option value="pull_down">Pull-Down interno</option>
                    </select>
                  </label>
                </div>

                {currentGpioCfg.mode === "pwm" && (
                  <div className="field-grid">
                    <label className="field">
                      <span>Frequência PWM (Hz)</span>
                      <input
                        type="number"
                        min={1}
                        max={40000000}
                        value={currentGpioCfg.pwm_frequency_hz ?? 5000}
                        onChange={(e) =>
                          void onUpdateGpio(selectedGpio, {
                            pwm_frequency_hz: Number(e.target.value) || 5000,
                          })
                        }
                      />
                    </label>
                    <label className="field">
                      <span>Resolução (bits)</span>
                      <input
                        type="number"
                        min={1}
                        max={16}
                        value={currentGpioCfg.pwm_resolution_bits ?? 8}
                        onChange={(e) =>
                          void onUpdateGpio(selectedGpio, {
                            pwm_resolution_bits: Number(e.target.value) || 8,
                          })
                        }
                      />
                    </label>
                  </div>
                )}

                <label className="field">
                  <span>Comentários e documentação</span>
                  <textarea
                    rows={3}
                    value={notesDraft}
                    placeholder="Documente a função deste pino no circuito..."
                    onChange={(e) => setNotesDraft(e.target.value)}
                    onBlur={() => {
                      if (notesDraft !== currentGpioCfg.notes) {
                        void onUpdateGpio(selectedGpio, { notes: notesDraft });
                      }
                    }}
                  />
                </label>
              </div>

              {spec && (
                <div className="inspector-card">
                  <div className="card-title">Capacidades & Restrições ({mcu?.family})</div>
                  {spec.default_function && (
                    <div className="kv-row">
                      <span>Função padrão</span>
                      <span className="mono">{spec.default_function}</span>
                    </div>
                  )}
                  {spec.adc_channel && (
                    <div className="kv-row">
                      <span>Canal ADC</span>
                      <span className="mono">{spec.adc_channel}</span>
                    </div>
                  )}
                  {spec.dac_channel && (
                    <div className="kv-row">
                      <span>Canal DAC</span>
                      <span className="mono">{spec.dac_channel}</span>
                    </div>
                  )}
                  {spec.touch_channel && (
                    <div className="kv-row">
                      <span>Canal Touch</span>
                      <span className="mono">{spec.touch_channel}</span>
                    </div>
                  )}
                  {spec.rtc_gpio && (
                    <div className="kv-row">
                      <span>RTC</span>
                      <span className="mono">{spec.rtc_gpio}</span>
                    </div>
                  )}

                  <div className="sublabel">Capacidades suportadas</div>
                  <div className="chip-row">
                    {spec.capabilities.length === 0 ? (
                      <span className="muted">Nenhuma capacidade disponível</span>
                    ) : (
                      spec.capabilities.map((c) => (
                        <span key={c} className="chip">
                          {c}
                        </span>
                      ))
                    )}
                  </div>

                  <div className="sublabel">Restrições de hardware</div>
                  <div className="chip-row">
                    {spec.restrictions.length === 0 ? (
                      <span className="chip ok">
                        <CheckCircle2 size={11} /> Sem restrições especiais
                      </span>
                    ) : (
                      spec.restrictions.map((r) => (
                        <span
                          key={r}
                          className={`chip ${
                            r === "flash_reserved" || r === "input_only" ? "danger" : "warn"
                          }`}
                        >
                          {r}
                        </span>
                      ))
                    )}
                  </div>

                  {spec.notes && <p className="card-note">{spec.notes}</p>}
                </div>
              )}

              <div className="inspector-card">
                <div className="card-title">Rastreabilidade no Projeto</div>
                <div className="kv-row">
                  <span>Componentes vinculados</span>
                  <span className="mono">{currentGpioCfg.component_ids.length}</span>
                </div>
                {currentGpioCfg.component_ids.length > 0 && (
                  <div className="chip-row">
                    {currentGpioCfg.component_ids.map((cid) => {
                      const inst = project.components.find((c) => c.id === cid);
                      return (
                        <button
                          key={cid}
                          className="chip ok chip-btn"
                          onClick={() => onOpenSchematic(cid)}
                          title="Abrir componente no Esquema Elétrico"
                        >
                          {inst ? inst.name : cid}
                        </button>
                      );
                    })}
                  </div>
                )}
                <div className="kv-row">
                  <span>Blocos de lógica</span>
                  <span className="mono">{currentGpioCfg.block_ids.length}</span>
                </div>
                {currentGpioCfg.block_ids.length > 0 && (
                  <div className="chip-row">
                    {currentGpioCfg.block_ids.map((ref) => {
                      const [gId, nId] = ref.split(":");
                      return (
                        <button
                          key={ref}
                          className="chip accent chip-btn"
                          onClick={() => onFocusBlock(gId, nId)}
                          title="Abrir este bloco no editor visual"
                        >
                          {ref}
                        </button>
                      );
                    })}
                  </div>
                )}
                <div className="kv-row">
                  <span>Referência no esquema</span>
                  <span className="mono">{currentGpioCfg.schematic_ref ?? "—"}</span>
                </div>
              </div>
            </>
          );
        })()}

        {selection.kind === "board" && board && (
          <>
            <div className="inspector-hero">
              <div className="hero-title">{board.model}</div>
              <span className="muted">
                {board.manufacturer} · Revisão {board.revision} · {board.pin_count} pinos
              </span>
            </div>

            <div className="inspector-card">
              <div className="card-title">Descrição</div>
              <p className="card-note">{board.description}</p>
            </div>

            <div className="inspector-card">
              <div className="card-title">Alimentação & Regulador</div>
              <div className="kv-row">
                <span>Regulador</span>
                <span className="mono">{board.power_circuit.regulator}</span>
              </div>
              <div className="kv-row">
                <span>Tensão lógica</span>
                <span className="mono">{board.power_circuit.logic_voltage_v} V</span>
              </div>
              <div className="kv-row">
                <span>VIN recomendado</span>
                <span className="mono">
                  {board.power_circuit.vin_min_v}V – {board.power_circuit.vin_max_v}V
                </span>
              </div>
              {board.power_circuit.max_3v3_output_ma && (
                <div className="kv-row">
                  <span>Corrente máx. 3.3V</span>
                  <span className="mono">{board.power_circuit.max_3v3_output_ma} mA</span>
                </div>
              )}
              {board.power_circuit.notes && (
                <p className="card-note">{board.power_circuit.notes}</p>
              )}
            </div>

            <div className="inspector-card">
              <div className="card-title">Componentes Onboard</div>
              {board.onboard_components.map((c) => (
                <div key={c.id} className="list-block">
                  <div className="list-block-head">
                    <strong>{c.name}</strong>
                    {c.gpio !== null && c.gpio !== undefined && (
                      <span className="chip accent">GPIO{c.gpio}</span>
                    )}
                  </div>
                  {c.notes && <p className="card-note">{c.notes}</p>}
                </div>
              ))}
            </div>

            <div className="inspector-card">
              <div className="card-title">Frameworks / PlatformIO</div>
              {board.frameworks.map((fw) => (
                <div key={fw.framework} className="kv-row">
                  <span className="mono">{fw.framework}</span>
                  <span className="mono">
                    {fw.platformio_platform} / {fw.platformio_board}
                  </span>
                </div>
              ))}
            </div>

            <ProvenanceCard provenance={board.provenance} />
          </>
        )}

        {selection.kind === "mcu" && mcu && (
          <>
            <div className="inspector-hero">
              <div className="hero-title">{mcu.model}</div>
              <span className="muted">
                {mcu.manufacturer} · {mcu.architecture}
              </span>
            </div>

            <div className="inspector-card">
              <div className="card-title">Especificações do Silício</div>
              <div className="kv-row">
                <span>Família</span>
                <span className="mono">{mcu.family}</span>
              </div>
              <div className="kv-row">
                <span>Clock</span>
                <span className="mono">{mcu.clock_mhz} MHz</span>
              </div>
              <div className="kv-row">
                <span>Flash / SRAM</span>
                <span className="mono">
                  {mcu.flash_mb} MB / {mcu.sram_kb} KB
                </span>
              </div>
              <div className="kv-row">
                <span>GPIOs catalogados</span>
                <span className="mono">{mcu.gpios.length}</span>
              </div>
            </div>

            <div className="inspector-card">
              <div className="card-title">Limites Elétricos</div>
              <div className="kv-row">
                <span>Tensão lógica</span>
                <span className="mono">{mcu.electrical_limits.logic_voltage_v} V</span>
              </div>
              <div className="kv-row">
                <span>Entrada máxima GPIO</span>
                <span className="mono">{mcu.electrical_limits.max_input_voltage_v} V</span>
              </div>
              <div className="kv-row">
                <span>Corrente segura/pino</span>
                <span className="mono">{mcu.electrical_limits.recommended_gpio_current_ma} mA</span>
              </div>
              <div className="kv-row">
                <span>Corrente máx. absoluta</span>
                <span className="mono">{mcu.electrical_limits.absolute_max_gpio_current_ma} mA</span>
              </div>
              {mcu.electrical_limits.notes && (
                <p className="card-note">{mcu.electrical_limits.notes}</p>
              )}
            </div>

            <div className="inspector-card">
              <div className="card-title">Periféricos Internos</div>
              <div className="chip-row">
                <span className="chip">UART ×{mcu.peripherals.uart_count}</span>
                <span className="chip">SPI ×{mcu.peripherals.spi_count}</span>
                <span className="chip">I2C ×{mcu.peripherals.i2c_count}</span>
                <span className="chip">PWM ×{mcu.peripherals.pwm_channels}</span>
                <span className="chip">ADC {mcu.peripherals.adc_resolution_bits}-bit</span>
                <span className="chip">DAC ×{mcu.peripherals.dac_channels}</span>
                <span className="chip">Touch ×{mcu.peripherals.touch_channels}</span>
                {mcu.peripherals.wifi && <span className="chip accent">Wi-Fi</span>}
                {mcu.peripherals.bluetooth && <span className="chip accent">Bluetooth</span>}
              </div>
            </div>

            <ProvenanceCard provenance={mcu.provenance} />
          </>
        )}

        {selection.kind === "project" && (
          <>
            <div className="inspector-hero">
              <div className="hero-title">{project.metadata.name}</div>
              <span className="mono muted">Schema v{project.schema_version}</span>
            </div>

            <div className="inspector-card">
              <div className="card-title">Metadados do Projeto</div>
              <label className="field">
                <span>Nome do projeto</span>
                <input
                  type="text"
                  value={projName}
                  onChange={(e) => setProjName(e.target.value)}
                  onBlur={() => {
                    if (projName.trim() && projName !== project.metadata.name) {
                      void onUpdateProject({ name: projName.trim() });
                    }
                  }}
                />
              </label>
              <label className="field">
                <span>Descrição</span>
                <textarea
                  rows={3}
                  value={projDesc}
                  onChange={(e) => setProjDesc(e.target.value)}
                  onBlur={() => {
                    if (projDesc !== project.metadata.description) {
                      void onUpdateProject({ description: projDesc });
                    }
                  }}
                />
              </label>
            </div>

            <div className="inspector-card">
              <div className="card-title">Recursos de Sistema (Validação)</div>
              <label className="checkbox-row">
                <input
                  type="checkbox"
                  checked={project.features.wifi_enabled}
                  onChange={(e) =>
                    void onUpdateProject({
                      features: { ...project.features, wifi_enabled: e.target.checked },
                    })
                  }
                />
                <span>Wi-Fi habilitado (bloqueia ADC2 no ESP32)</span>
              </label>

              <label className="checkbox-row">
                <input
                  type="checkbox"
                  checked={project.features.bluetooth_enabled}
                  onChange={(e) =>
                    void onUpdateProject({
                      features: { ...project.features, bluetooth_enabled: e.target.checked },
                    })
                  }
                />
                <span>Bluetooth habilitado</span>
              </label>

              <label className="checkbox-row">
                <input
                  type="checkbox"
                  checked={project.features.serial_console_enabled}
                  onChange={(e) =>
                    void onUpdateProject({
                      features: {
                        ...project.features,
                        serial_console_enabled: e.target.checked,
                      },
                    })
                  }
                />
                <span>Console Serial USB ativo (avisa conflito UART0)</span>
              </label>
            </div>
          </>
        )}

        {selection.kind === "block" && (() => {
          const graph = findGraph(workspace, selection.graphId);
          const node = graph?.nodes.find((n) => n.id === selection.nodeId);
          if (!graph || !node) {
            return <div className="empty-hint">Bloco não encontrado no grafo atual.</div>;
          }
          const def = catalog.find((c) => c.type === node.type);
          const diags = validation.diagnostics.filter(
            (d) => d.graph_id === graph.id && d.node_id === node.id
          );
          const exposedGpios = (board?.pins ?? [])
            .filter((p) => p.kind === "gpio" && p.gpio !== null && p.gpio !== undefined)
            .sort((a, b) => (a.gpio as number) - (b.gpio as number));

          const updateProp = (key: string, value: unknown) => {
            void onUpdateBlock(graph.id, node.id, {
              properties: { ...node.properties, [key]: value },
            });
          };

          return (
            <>
              <div className="inspector-hero">
                <div className="hero-title">
                  <Blocks size={16} />
                  <span>{def?.title ?? node.type}</span>
                </div>
                <span className="mono muted">
                  {node.type} · grafo {graph.name}
                </span>
              </div>

              {diags.length > 0 && (
                <div className="inspector-card">
                  <div className="card-title">Diagnósticos do Bloco</div>
                  <div className="diag-stack">
                    {diags.map((d, idx) => (
                      <div key={`${d.code}-${idx}`} className={`mini-diag sev-${d.severity}`}>
                        <div className="mini-diag-head">
                          {d.severity === "error" ? (
                            <XCircle size={13} />
                          ) : d.severity === "warning" ? (
                            <AlertTriangle size={13} />
                          ) : (
                            <Info size={13} />
                          )}
                          <span className="mono">{d.code}</span>
                        </div>
                        <p>{d.message}</p>
                        {d.suggestion && <small>{d.suggestion}</small>}
                      </div>
                    ))}
                  </div>
                </div>
              )}

              <div className="inspector-card">
                <div className="card-title">Propriedades do Bloco</div>

                <label className="field">
                  <span>Rótulo personalizado</span>
                  <input
                    type="text"
                    value={node.label ?? ""}
                    placeholder={def?.title ?? ""}
                    onChange={(e) =>
                      void onUpdateBlock(graph.id, node.id, { label: e.target.value || null })
                    }
                  />
                </label>

                {def?.properties.map((prop) => {
                  const val = node.properties[prop.key] ?? prop.default ?? "";
                  if (prop.kind === "gpio") {
                    return (
                      <label key={prop.key} className="field">
                        <span>{prop.label}</span>
                        <select
                          value={val === null || val === undefined ? "" : String(val)}
                          onChange={(e) =>
                            updateProp(
                              prop.key,
                              e.target.value === "" ? null : Number(e.target.value)
                            )
                          }
                        >
                          <option value="">(Usar conexão gpio_ref ou selecionar...)</option>
                          {exposedGpios.map((p) => {
                            const g = p.gpio as number;
                            const alias = project.gpios[String(g)]?.alias;
                            return (
                              <option key={g} value={String(g)}>
                                GPIO{g} · {p.label}
                                {alias ? ` (${alias})` : ""}
                              </option>
                            );
                          })}
                        </select>
                      </label>
                    );
                  }
                  if (prop.kind === "variable") {
                    return (
                      <label key={prop.key} className="field">
                        <span>{prop.label}</span>
                        <select
                          value={String(val)}
                          onChange={(e) => updateProp(prop.key, e.target.value)}
                        >
                          <option value="">Selecione uma variável...</option>
                          {project.variables.map((v) => (
                            <option key={v.id} value={v.id}>
                              {v.name} ({v.data_type})
                            </option>
                          ))}
                        </select>
                      </label>
                    );
                  }
                  if (prop.kind === "select") {
                    return (
                      <label key={prop.key} className="field">
                        <span>{prop.label}</span>
                        <select
                          value={String(val)}
                          onChange={(e) => updateProp(prop.key, e.target.value)}
                        >
                          {prop.options.map((opt) => (
                            <option key={opt.value} value={opt.value}>
                              {opt.label}
                            </option>
                          ))}
                        </select>
                      </label>
                    );
                  }
                  if (prop.kind === "boolean") {
                    return (
                      <label key={prop.key} className="checkbox-row">
                        <input
                          type="checkbox"
                          checked={Boolean(val)}
                          onChange={(e) => updateProp(prop.key, e.target.checked)}
                        />
                        <span>{prop.label}</span>
                      </label>
                    );
                  }
                  if (prop.kind === "number") {
                    return (
                      <label key={prop.key} className="field">
                        <span>{prop.label}</span>
                        <input
                          type="number"
                          value={val === "" ? "" : Number(val)}
                          min={prop.min_value ?? undefined}
                          max={prop.max_value ?? undefined}
                          onChange={(e) =>
                            updateProp(
                              prop.key,
                              e.target.value === "" ? 0 : Number(e.target.value)
                            )
                          }
                        />
                      </label>
                    );
                  }
                  return (
                    <label key={prop.key} className="field">
                      <span>{prop.label}</span>
                      <input
                        type="text"
                        value={String(val)}
                        onChange={(e) => updateProp(prop.key, e.target.value)}
                      />
                    </label>
                  );
                })}

                <label className="field">
                  <span>Comentário</span>
                  <textarea
                    rows={2}
                    value={node.comment}
                    onChange={(e) =>
                      void onUpdateBlock(graph.id, node.id, { comment: e.target.value })
                    }
                  />
                </label>

                {node.type === "logic.call_function" &&
                  typeof node.properties.target_graph_id === "string" &&
                  node.properties.target_graph_id && (
                    <button
                      className="btn-accent"
                      onClick={() =>
                        onFocusBlock(String(node.properties.target_graph_id))
                      }
                    >
                      Abrir grafo de {String(node.properties.function_name ?? "função")}() →
                    </button>
                  )}

                {!def?.singleton_in_graph && (
                  <button
                    className="btn-danger"
                    onClick={() => void onDeleteBlock(graph.id, node.id)}
                  >
                    <Trash2 size={13} />
                    <span>Remover bloco</span>
                  </button>
                )}
              </div>

              {def && (
                <div className="inspector-card">
                  <div className="card-title">Documentação do Bloco</div>
                  <p className="card-note">{def.description}</p>
                  <div className="kv-row">
                    <span>Seguro em Interrupção (ISR)</span>
                    <span className={`chip ${def.isr_safe ? "ok" : "warn"}`}>
                      {def.isr_safe ? "Sim" : "Não recomendado"}
                    </span>
                  </div>
                  {def.required_gpio_capability && (
                    <div className="kv-row">
                      <span>Capacidade GPIO exigida</span>
                      <span className="chip accent">{def.required_gpio_capability}</span>
                    </div>
                  )}
                </div>
              )}
            </>
          );
        })()}

        {selection.kind === "variable" && (() => {
          const variable = project.variables.find((v) => v.id === selection.variableId);
          if (!variable) {
            return <div className="empty-hint">Variável não encontrada.</div>;
          }
          return (
            <>
              <div className="inspector-hero">
                <div className="hero-title">
                  <Variable size={16} />
                  <span className="mono">{variable.name}</span>
                </div>
                <span className="mono muted">
                  {variable.is_const ? "const " : ""}
                  {variable.data_type}
                </span>
              </div>

              <div className="inspector-card">
                <div className="card-title">Configuração da Variável</div>
                <label className="field">
                  <span>Nome (identificador C++)</span>
                  <input
                    type="text"
                    value={variable.name}
                    onChange={(e) => {
                      const val = e.target.value.trim();
                      if (/^[A-Za-z_][A-Za-z0-9_]*$/.test(val)) {
                        void onUpdateVariable(variable.id, { name: val });
                      }
                    }}
                  />
                </label>

                <label className="field">
                  <span>Tipo de dado</span>
                  <select
                    value={variable.data_type}
                    onChange={(e) =>
                      void onUpdateVariable(variable.id, {
                        data_type: e.target.value as DataType,
                      })
                    }
                  >
                    <option value="int">int (Inteiro)</option>
                    <option value="float">float (Decimal)</option>
                    <option value="bool">bool (Booleano)</option>
                    <option value="string">string (Texto)</option>
                  </select>
                </label>

                <label className="field">
                  <span>Valor inicial</span>
                  <input
                    type="text"
                    value={String(variable.initial_value ?? "")}
                    onChange={(e) => {
                      const raw = e.target.value;
                      let parsed: unknown = raw;
                      if (variable.data_type === "int") parsed = Number.parseInt(raw, 10) || 0;
                      else if (variable.data_type === "float")
                        parsed = Number.parseFloat(raw) || 0;
                      else if (variable.data_type === "bool") parsed = raw === "true";
                      void onUpdateVariable(variable.id, { initial_value: parsed });
                    }}
                  />
                </label>

                <label className="checkbox-row">
                  <input
                    type="checkbox"
                    checked={variable.is_const}
                    onChange={(e) =>
                      void onUpdateVariable(variable.id, { is_const: e.target.checked })
                    }
                  />
                  <span>Constante (somente leitura)</span>
                </label>

                <label className="field">
                  <span>Notas</span>
                  <textarea
                    rows={2}
                    value={variable.notes}
                    onChange={(e) =>
                      void onUpdateVariable(variable.id, { notes: e.target.value })
                    }
                  />
                </label>

                <button
                  className="btn-danger"
                  onClick={() => void onDeleteVariable(variable.id)}
                >
                  <Trash2 size={13} />
                  <span>Excluir variável</span>
                </button>
              </div>
            </>
          );
        })()}

        {selection.kind === "component" && (() => {
          const inst = project.components.find((c) => c.id === selection.instanceId);
          if (!inst) {
            return <div className="empty-hint">Componente não encontrado no projeto.</div>;
          }
          const cdef = componentsCatalog.find((c) => c.id === inst.component_id);
          const diags = validation.diagnostics.filter(
            (d) => d.target_kind === "component" && d.target_id === inst.id
          );
          const exposedGpios = (board?.pins ?? [])
            .filter((p) => p.kind === "gpio" && p.gpio !== null && p.gpio !== undefined)
            .sort((a, b) => (a.gpio as number) - (b.gpio as number));

          const signalTerminals = (cdef?.terminals ?? []).filter((t) =>
            ["digital", "analog", "i2c_sda", "i2c_scl", "pwm"].includes(t.kind)
          );

          return (
            <>
              <div className="inspector-hero">
                <div className="hero-title">
                  <Box size={16} />
                  <span>{inst.name}</span>
                </div>
                <span className="mono muted">
                  {cdef ? `${cdef.manufacturer} · ${cdef.model || cdef.category}` : inst.component_id}
                </span>
              </div>

              {diags.length > 0 && (
                <div className="inspector-card">
                  <div className="card-title">Diagnósticos Elétricos</div>
                  <div className="diag-stack">
                    {diags.map((d, i) => (
                      <div key={`${d.code}-${i}`} className={`mini-diag sev-${d.severity}`}>
                        <div className="mini-diag-head">
                          {d.severity === "error" ? (
                            <XCircle size={13} />
                          ) : d.severity === "warning" ? (
                            <AlertTriangle size={13} />
                          ) : (
                            <Info size={13} />
                          )}
                          <span className="mono">{d.code}</span>
                        </div>
                        <p>{d.message}</p>
                        {d.suggestion && <small>{d.suggestion}</small>}
                      </div>
                    ))}
                  </div>
                </div>
              )}

              <div className="inspector-card">
                <div className="card-title">Propriedades da Instância</div>
                <label className="field">
                  <span>Nome no projeto</span>
                  <input
                    type="text"
                    value={inst.name}
                    onChange={(e) =>
                      void onUpdateComponent(inst.id, { name: e.target.value })
                    }
                  />
                </label>

                {signalTerminals.map((term) => {
                  const bound = inst.gpio_bindings[term.id];
                  return (
                    <label key={term.id} className="field">
                      <span>GPIO associado ao terminal {term.label}</span>
                      <select
                        value={bound !== undefined ? String(bound) : ""}
                        onChange={(e) => {
                          const next = { ...inst.gpio_bindings };
                          if (e.target.value === "") delete next[term.id];
                          else next[term.id] = Number(e.target.value);
                          void onUpdateComponent(inst.id, { gpio_bindings: next });
                        }}
                      >
                        <option value="">Nenhum GPIO associado</option>
                        {exposedGpios.map((p) => {
                          const g = p.gpio as number;
                          const alias = project.gpios[String(g)]?.alias;
                          return (
                            <option key={g} value={String(g)}>
                              GPIO{g} · {p.label}
                              {alias ? ` (${alias})` : ""}
                            </option>
                          );
                        })}
                      </select>
                    </label>
                  );
                })}

                <label className="field">
                  <span>Notas</span>
                  <textarea
                    rows={2}
                    value={inst.notes}
                    onChange={(e) =>
                      void onUpdateComponent(inst.id, { notes: e.target.value })
                    }
                  />
                </label>

                <button
                  className="btn-danger"
                  onClick={() => void onDeleteComponent(inst.id)}
                >
                  <Trash2 size={13} />
                  <span>Remover componente</span>
                </button>
              </div>

              {cdef && (
                <>
                  <div className="inspector-card">
                    <div className="card-title">Limites Elétricos & Requisitos</div>
                    <p className="card-note">{cdef.description}</p>
                    {cdef.electrical_limits.nominal_voltage_v !== null &&
                      cdef.electrical_limits.nominal_voltage_v !== undefined && (
                        <div className="kv-row">
                          <span>Tensão nominal</span>
                          <span className="mono">{cdef.electrical_limits.nominal_voltage_v} V</span>
                        </div>
                      )}
                    {cdef.electrical_limits.max_voltage_v !== null &&
                      cdef.electrical_limits.max_voltage_v !== undefined && (
                        <div className="kv-row">
                          <span>Tensão máxima</span>
                          <span className="mono">{cdef.electrical_limits.max_voltage_v} V</span>
                        </div>
                      )}
                    {cdef.electrical_limits.typical_current_ma !== null &&
                      cdef.electrical_limits.typical_current_ma !== undefined && (
                        <div className="kv-row">
                          <span>Corrente típica</span>
                          <span className="mono">{cdef.electrical_limits.typical_current_ma} mA</span>
                        </div>
                      )}
                    {cdef.electrical_limits.resistance_ohms !== null &&
                      cdef.electrical_limits.resistance_ohms !== undefined && (
                        <div className="kv-row">
                          <span>Resistência</span>
                          <span className="mono">{cdef.electrical_limits.resistance_ohms} Ω</span>
                        </div>
                      )}
                    {cdef.electrical_limits.requires_current_limiting_resistor && (
                      <span className="chip warn">Exige resistor limitador em série</span>
                    )}
                    {cdef.required_libraries.length > 0 && (
                      <>
                        <div className="sublabel">Bibliotecas PlatformIO (lib_deps)</div>
                        <div className="chip-row">
                          {cdef.required_libraries.map((lib) => (
                            <span key={lib} className="chip accent">
                              {lib}
                            </span>
                          ))}
                        </div>
                      </>
                    )}
                  </div>

                  <ProvenanceCard provenance={cdef.provenance} />
                </>
              )}
            </>
          );
        })()}

        {selection.kind === "wire" && (() => {
          const wire = project.schematic.wires.find((w) => w.id === selection.wireId);
          if (!wire) {
            return <div className="empty-hint">Fio não encontrado no esquema.</div>;
          }
          return (
            <>
              <div className="inspector-hero">
                <div className="hero-title">
                  <Cable size={16} />
                  <span>Ligação Elétrica</span>
                </div>
                <span className="mono muted">
                  {wire.from_node}.{wire.from_terminal} ↔ {wire.to_node}.{wire.to_terminal}
                </span>
              </div>

              <div className="inspector-card">
                <div className="card-title">Estado da Ligação (Seção 9)</div>
                <label className="checkbox-row">
                  <input
                    type="checkbox"
                    checked={wire.physical_verified}
                    onChange={(e) =>
                      void onUpdateWire(wire.id, { physical_verified: e.target.checked })
                    }
                  />
                  <span>Conexão física montada e verificada na bancada</span>
                </label>
                <p className="card-note">
                  {wire.physical_verified
                    ? "Fio confirmado fisicamente na montagem real."
                    : "Apenas desenhado/planejado no projeto; ainda não confirmado no hardware físico."}
                </p>

                <label className="field">
                  <span>Rótulo da Net</span>
                  <input
                    type="text"
                    value={wire.net_label}
                    placeholder="ex.: NET_LED, I2C_SDA, 3V3"
                    onChange={(e) =>
                      void onUpdateWire(wire.id, { net_label: e.target.value })
                    }
                  />
                </label>

                <label className="field">
                  <span>Tipo de fio</span>
                  <select
                    value={wire.wire_kind}
                    onChange={(e) =>
                      void onUpdateWire(wire.id, { wire_kind: e.target.value })
                    }
                  >
                    <option value="signal">Sinal (GPIO / Barramento)</option>
                    <option value="power">Alimentação (3V3 / 5V)</option>
                    <option value="gnd">Terra (GND)</option>
                  </select>
                </label>

                <label className="field">
                  <span>Notas de montagem</span>
                  <textarea
                    rows={2}
                    value={wire.notes}
                    onChange={(e) =>
                      void onUpdateWire(wire.id, { notes: e.target.value })
                    }
                  />
                </label>
              </div>
            </>
          );
        })()}
      </div>
    </aside>
  );
};
