import React, { useEffect, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  Cpu,
  Info,
  ShieldCheck,
  XCircle,
} from "lucide-react";
import type {
  GpioConfig,
  GpioMode,
  InitialState,
  Provenance,
  PullMode,
  SelectionTarget,
  WorkspaceSnapshot,
} from "../types/ide";

interface InspectorPanelProps {
  workspace: WorkspaceSnapshot;
  selection: SelectionTarget;
  onUpdateGpio: (gpio: number, patch: Partial<GpioConfig>) => Promise<void>;
  onUpdateProject: (patch: {
    name?: string;
    description?: string;
    author?: string;
    features?: WorkspaceSnapshot["project"]["features"];
  }) => Promise<void>;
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

export const InspectorPanel: React.FC<InspectorPanelProps> = ({
  workspace,
  selection,
  onUpdateGpio,
  onUpdateProject,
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

  return (
    <aside className="panel panel-right">
      <div className="panel-header">
        <span>INSPECTOR</span>
        <span className="header-sub">{selection.kind.toUpperCase()}</span>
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
                <div className="kv-row">
                  <span>Blocos de lógica</span>
                  <span className="mono">{currentGpioCfg.block_ids.length}</span>
                </div>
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
      </div>
    </aside>
  );
};
