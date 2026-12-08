import React, { useMemo, useState } from "react";
import {
  AlertTriangle,
  Blocks,
  CircuitBoard,
  Code2,
  Layers,
  TableProperties,
  XCircle,
} from "lucide-react";
import type {
  BlockDefinition,
  BlockNode,
  CenterTab,
  ComponentDefinition,
  DataType,
  Diagnostic,
  GpioSpec,
  GraphEdge,
  PhysicalPin,
  SchematicNode,
  SchematicWire,
  SelectionTarget,
  WorkspaceSnapshot,
} from "../types/ide";
import { BlockEditorView } from "./BlockEditorView";
import { CodegenView } from "./CodegenView";
import { SchematicView } from "./SchematicView";

interface BoardPinoutViewProps {
  workspace: WorkspaceSnapshot;
  catalog: BlockDefinition[];
  componentsCatalog: ComponentDefinition[];
  activeTab: CenterTab;
  activeGraphId: string;
  selection: SelectionTarget;
  building: boolean;
  onChangeTab: (tab: CenterTab) => void;
  onSelectGraph: (graphId: string) => void;
  onSelect: (target: SelectionTarget) => void;
  onSaveGraph: (graphId: string, nodes: BlockNode[], edges: GraphEdge[]) => Promise<void>;
  onCreateGraph: (name: string, kind: "event" | "interrupt" | "timer" | "function") => Promise<void>;
  onCreateVariable: (payload: {
    name: string;
    data_type: DataType;
    initial_value: unknown;
    is_const?: boolean;
  }) => Promise<void>;
  onAddComponent: (componentId: string) => Promise<void>;
  onSaveSchematic: (nodes: SchematicNode[], wires: SchematicWire[]) => Promise<void>;
  onToggleWireVerified: (wireId: string, verified: boolean) => Promise<void>;
  onCompile: () => Promise<void>;
  onUpload: () => Promise<void>;
  onFocusBlock: (graphId: string, nodeId?: string) => void;
  onLog: (msg: string) => void;
}

type MatrixFilter = "all" | "configured" | "adc1" | "adc2" | "dac" | "touch" | "restricted";

function pinKindColor(pin: PhysicalPin, mode?: string): string {
  if (pin.kind === "power") return "#ef4444";
  if (pin.kind === "gnd") return "#475569";
  if (pin.kind === "en") return "#f59e0b";
  if (mode && mode !== "unassigned") return "#38bdf8";
  return "#22c55e";
}

export const BoardPinoutView: React.FC<BoardPinoutViewProps> = ({
  workspace,
  catalog,
  componentsCatalog,
  activeTab,
  activeGraphId,
  selection,
  building,
  onChangeTab,
  onSelectGraph,
  onSelect,
  onSaveGraph,
  onCreateGraph,
  onCreateVariable,
  onAddComponent,
  onSaveSchematic,
  onToggleWireVerified,
  onCompile,
  onUpload,
  onFocusBlock,
  onLog,
}) => {
  const [filter, setFilter] = useState<MatrixFilter>("all");
  const { board, mcu, project, validation } = workspace;

  const diagByGpio = useMemo(() => {
    const map = new Map<number, Diagnostic[]>();
    for (const d of validation.diagnostics) {
      if (d.gpio !== null && d.gpio !== undefined) {
        const list = map.get(d.gpio) ?? [];
        list.push(d);
        map.set(d.gpio, list);
      }
    }
    return map;
  }, [validation.diagnostics]);

  const specByGpio = useMemo(() => {
    const map = new Map<number, GpioSpec>();
    for (const g of mcu?.gpios ?? []) {
      map.set(g.gpio, g);
    }
    return map;
  }, [mcu]);

  const leftPins = useMemo(
    () =>
      (board?.pins ?? [])
        .filter((p) => p.side === "left")
        .sort((a, b) => a.position - b.position),
    [board]
  );

  const rightPins = useMemo(
    () =>
      (board?.pins ?? [])
        .filter((p) => p.side === "right")
        .sort((a, b) => a.position - b.position),
    [board]
  );

  const rows = Math.max(leftPins.length, rightPins.length, 15);
  const rowHeight = 32;
  const topOffset = 108;
  const svgHeight = topOffset + rows * rowHeight + 68;
  const svgWidth = 820;
  const boardX = 280;
  const boardW = 260;
  const boardY = 24;
  const boardH = svgHeight - 48;

  const renderPinRow = (pin: PhysicalPin, isLeft: boolean) => {
    const y = topOffset + (pin.position - 1) * rowHeight;
    const isGpio = pin.kind === "gpio" && pin.gpio !== null && pin.gpio !== undefined;
    const gpioNum = isGpio ? (pin.gpio as number) : null;
    const cfg = gpioNum !== null ? project.gpios[String(gpioNum)] : undefined;
    const spec = gpioNum !== null ? specByGpio.get(gpioNum) : undefined;
    const diags = gpioNum !== null ? diagByGpio.get(gpioNum) ?? [] : [];
    const hasErr = diags.some((d) => d.severity === "error");
    const hasWarn = diags.some((d) => d.severity === "warning");
    const isSelected =
      selection.kind === "gpio" && gpioNum !== null && selection.gpio === gpioNum;

    const padX = isLeft ? boardX + 18 : boardX + boardW - 18;
    const labelX = isLeft ? boardX + 34 : boardX + boardW - 34;
    const tagX = isLeft ? boardX - 246 : boardX + boardW + 14;
    const tagW = 232;
    const accent = hasErr
      ? "#ef4444"
      : hasWarn
        ? "#f59e0b"
        : pinKindColor(pin, cfg?.mode);

    const restrictionShort =
      spec?.restrictions.includes("input_only")
        ? "IN ONLY"
        : spec?.restrictions.includes("strapping")
          ? "STRAP"
          : spec?.restrictions.includes("uart0_console")
            ? "UART0"
            : spec?.dac_channel
              ? spec.dac_channel
              : spec?.adc_channel && spec.capabilities.includes("adc1")
                ? "ADC1"
                : null;

    const handleClick = () => {
      if (gpioNum !== null) {
        onSelect({ kind: "gpio", gpio: gpioNum });
      } else {
        onSelect({ kind: "board" });
      }
    };

    return (
      <g
        key={pin.physical_pin}
        className={`pin-group ${isSelected ? "pin-selected" : ""}`}
        onClick={handleClick}
        style={{ cursor: "pointer" }}
      >
        {/* Trace line from external badge to PCB pad */}
        <line
          x1={isLeft ? tagX + tagW : padX + 7}
          y1={y}
          x2={isLeft ? padX - 7 : tagX}
          y2={y}
          stroke={isSelected ? "#38bdf8" : "#334155"}
          strokeWidth={isSelected ? 2 : 1.2}
        />

        {/* PCB copper pad */}
        <circle
          cx={padX}
          cy={y}
          r={6.5}
          fill="#0b1220"
          stroke={accent}
          strokeWidth={isSelected ? 3 : 2}
        />
        <circle cx={padX} cy={y} r={2.2} fill={accent} />

        {/* Silkscreen label inside PCB */}
        <text
          x={labelX}
          y={y + 4}
          textAnchor={isLeft ? "start" : "end"}
          fill="#e2e8f0"
          fontSize="11"
          fontFamily="ui-monospace, SFMono-Regular, Menlo, monospace"
          fontWeight={isSelected ? 700 : 600}
        >
          {pin.label}
        </text>

        {/* External interactive pill */}
        <rect
          x={tagX}
          y={y - 12}
          width={tagW}
          height={24}
          rx={5}
          fill={isSelected ? "#16263d" : "#111827"}
          stroke={
            hasErr
              ? "#ef4444"
              : hasWarn
                ? "#f59e0b"
                : isSelected
                  ? "#38bdf8"
                  : "#243045"
          }
          strokeWidth={isSelected || hasErr ? 1.6 : 1}
        />

        {/* Physical pin number */}
        <text
          x={isLeft ? tagX + 8 : tagX + tagW - 8}
          y={y + 4}
          textAnchor={isLeft ? "start" : "end"}
          fill="#64748b"
          fontSize="10"
          fontFamily="ui-monospace, monospace"
        >
          P{pin.physical_pin}
        </text>

        {/* Logical GPIO / Power text */}
        <text
          x={isLeft ? tagX + 36 : tagX + tagW - 36}
          y={y + 4}
          textAnchor={isLeft ? "start" : "end"}
          fill={isGpio ? "#f8fafc" : accent}
          fontSize="11"
          fontWeight={600}
          fontFamily="ui-monospace, monospace"
        >
          {isGpio
            ? `GPIO${gpioNum}${cfg?.alias ? ` · ${cfg.alias}` : ""}`
            : `${pin.label}${pin.voltage_v ? ` (${pin.voltage_v}V)` : ""}`}
        </text>

        {/* Mode or restriction chip on far side of pill */}
        {(cfg && cfg.mode !== "unassigned") || restrictionShort ? (
          <g>
            <rect
              x={isLeft ? tagX + tagW - 74 : tagX + 6}
              y={y - 8}
              width={68}
              height={16}
              rx={3}
              fill={
                hasErr
                  ? "rgba(239,68,68,0.2)"
                  : cfg && cfg.mode !== "unassigned"
                    ? "rgba(56,189,248,0.18)"
                    : "rgba(148,163,184,0.14)"
              }
            />
            <text
              x={isLeft ? tagX + tagW - 40 : tagX + 40}
              y={y + 3}
              textAnchor="middle"
              fill={
                hasErr
                  ? "#fca5a5"
                  : cfg && cfg.mode !== "unassigned"
                    ? "#7dd3fc"
                    : "#94a3b8"
              }
              fontSize="9"
              fontWeight={600}
              fontFamily="ui-monospace, monospace"
            >
              {(cfg && cfg.mode !== "unassigned"
                ? cfg.mode.replace("digital_", "DIG_").toUpperCase()
                : restrictionShort ?? ""
              ).slice(0, 9)}
            </text>
          </g>
        ) : null}
      </g>
    );
  };

  const matrixRows = useMemo(() => {
    if (!mcu) return [];
    const exposed = new Set(
      (board?.pins ?? []).map((p) => p.gpio).filter((g): g is number => g !== null && g !== undefined)
    );
    return mcu.gpios.filter((spec) => {
      const cfg = project.gpios[String(spec.gpio)];
      switch (filter) {
        case "configured":
          return cfg && cfg.mode !== "unassigned";
        case "adc1":
          return spec.capabilities.includes("adc1");
        case "adc2":
          return spec.capabilities.includes("adc2");
        case "dac":
          return spec.capabilities.includes("dac");
        case "touch":
          return spec.capabilities.includes("touch");
        case "restricted":
          return spec.restrictions.length > 0 || !exposed.has(spec.gpio);
        default:
          return true;
      }
    });
  }, [mcu, board, project.gpios, filter]);

  return (
    <main className="panel panel-center">
      <div className="workspace-tabs">
        <button
          className={`tab-btn ${activeTab === "pinout" ? "active" : ""}`}
          onClick={() => onChangeTab("pinout")}
        >
          <CircuitBoard size={14} />
          <span>Pinout da Placa</span>
        </button>
        <button
          className={`tab-btn ${activeTab === "matrix" ? "active" : ""}`}
          onClick={() => onChangeTab("matrix")}
        >
          <TableProperties size={14} />
          <span>Matriz de GPIOs ({mcu?.gpios.length ?? 0})</span>
        </button>
        <button
          className={`tab-btn ${activeTab === "blocks" ? "active" : ""}`}
          onClick={() => onChangeTab("blocks")}
        >
          <Blocks size={14} />
          <span>Editor de Blocos</span>
        </button>
        <button
          className={`tab-btn ${activeTab === "schematic" ? "active" : ""}`}
          onClick={() => onChangeTab("schematic")}
        >
          <Layers size={14} />
          <span>Esquema Elétrico</span>
        </button>
        <button
          className={`tab-btn ${activeTab === "cpp" ? "active" : ""}`}
          onClick={() => onChangeTab("cpp")}
        >
          <Code2 size={14} />
          <span>C++ & IR/AST</span>
        </button>
      </div>

      {activeTab === "pinout" && board && (
        <div className="panel-scroll pinout-stage">
          <div className="pinout-legend">
            <span className="legend-item">
              <i style={{ background: "#38bdf8" }} /> Configurado
            </span>
            <span className="legend-item">
              <i style={{ background: "#22c55e" }} /> GPIO Livre
            </span>
            <span className="legend-item">
              <i style={{ background: "#ef4444" }} /> Alimentação / Erro
            </span>
            <span className="legend-item">
              <i style={{ background: "#f59e0b" }} /> EN / Aviso
            </span>
            <span className="legend-item">
              <i style={{ background: "#475569" }} /> GND
            </span>
            <span className="legend-tip">
              Clique em qualquer pino para configurar e validar no Inspector →
            </span>
          </div>

          <div className="svg-wrapper">
            <svg
              viewBox={`0 0 ${svgWidth} ${svgHeight}`}
              className="board-svg"
              role="img"
              aria-label={`Pinout interativo da placa ${board.model}`}
            >
              {/* PCB Body */}
              <rect
                x={boardX}
                y={boardY}
                width={boardW}
                height={boardH}
                rx={12}
                fill="#0b1523"
                stroke="#1e3a5f"
                strokeWidth={2}
              />

              {/* PCB Antenna Area */}
              <rect
                x={boardX + 52}
                y={boardY + 8}
                width={boardW - 104}
                height={26}
                rx={4}
                fill="#111d2e"
                stroke="#334155"
                strokeDasharray="4 3"
              />
              <text
                x={boardX + boardW / 2}
                y={boardY + 25}
                textAnchor="middle"
                fill="#94a3b8"
                fontSize="10"
                fontFamily="ui-monospace, monospace"
              >
                2.4GHz PCB ANTENNA
              </text>

              {/* ESP-WROOM-32 Metal Shield */}
              <rect
                x={boardX + 46}
                y={boardY + 42}
                width={boardW - 92}
                height={155}
                rx={6}
                fill="#1e293b"
                stroke="#475569"
                strokeWidth={1.5}
                style={{ cursor: "pointer" }}
                onClick={() => onSelect({ kind: "mcu" })}
              />
              <text
                x={boardX + boardW / 2}
                y={boardY + 105}
                textAnchor="middle"
                fill="#e2e8f0"
                fontSize="13"
                fontWeight={700}
                fontFamily="ui-monospace, monospace"
                style={{ pointerEvents: "none" }}
              >
                {mcu?.family ?? "ESP32"}
              </text>
              <text
                x={boardX + boardW / 2}
                y={boardY + 124}
                textAnchor="middle"
                fill="#94a3b8"
                fontSize="9.5"
                fontFamily="ui-monospace, monospace"
                style={{ pointerEvents: "none" }}
              >
                {(mcu?.model ?? "MCU").slice(0, 22)}
              </text>
              <text
                x={boardX + boardW / 2}
                y={boardY + 144}
                textAnchor="middle"
                fill="#64748b"
                fontSize="9"
                fontFamily="ui-monospace, monospace"
                style={{ pointerEvents: "none" }}
              >
                {mcu
                  ? `${mcu.electrical_limits.logic_voltage_v}V · ${mcu.clock_mhz} MHz · ${mcu.flash_mb}MB`
                  : "3.3V Logic"}
              </text>

              {/* Board silkscreen title */}
              <text
                x={boardX + boardW / 2}
                y={boardY + 235}
                textAnchor="middle"
                fill="#cbd5e1"
                fontSize="11"
                fontWeight={600}
                fontFamily="ui-monospace, monospace"
                style={{ cursor: "pointer" }}
                onClick={() => onSelect({ kind: "board" })}
              >
                {board.manufacturer} {board.model}
              </text>

              {/* Onboard LED indicator (dynamic from board definition) */}
              {(() => {
                const led = board.onboard_components.find(
                  (c) => c.kind === "led" && c.gpio !== null && c.gpio !== undefined
                );
                if (!led || led.gpio === null || led.gpio === undefined) return null;
                const ledGpio = led.gpio;
                return (
                  <g
                    style={{ cursor: "pointer" }}
                    onClick={() => onSelect({ kind: "gpio", gpio: ledGpio })}
                  >
                    <circle
                      cx={boardX + boardW - 66}
                      cy={boardY + boardH - 86}
                      r={6}
                      fill={
                        project.gpios[String(ledGpio)]?.mode !== "unassigned"
                          ? "#38bdf8"
                          : "#1e3a5f"
                      }
                      stroke="#7dd3fc"
                      strokeWidth={1.2}
                    />
                    <text
                      x={boardX + boardW - 66}
                      y={boardY + boardH - 70}
                      textAnchor="middle"
                      fill="#7dd3fc"
                      fontSize="8.5"
                      fontFamily="ui-monospace, monospace"
                    >
                      LED (IO{ledGpio})
                    </text>
                  </g>
                );
              })()}

              {/* EN and BOOT buttons */}
              <rect
                x={boardX + 54}
                y={boardY + boardH - 54}
                width={34}
                height={20}
                rx={3}
                fill="#1e293b"
                stroke="#64748b"
              />
              <text
                x={boardX + 71}
                y={boardY + boardH - 41}
                textAnchor="middle"
                fill="#cbd5e1"
                fontSize="9"
                fontFamily="ui-monospace, monospace"
              >
                EN
              </text>

              <rect
                x={boardX + boardW - 88}
                y={boardY + boardH - 54}
                width={38}
                height={20}
                rx={3}
                fill="#1e293b"
                stroke="#64748b"
              />
              <text
                x={boardX + boardW - 69}
                y={boardY + boardH - 41}
                textAnchor="middle"
                fill="#cbd5e1"
                fontSize="9"
                fontFamily="ui-monospace, monospace"
              >
                BOOT
              </text>

              {/* Micro-USB port */}
              <rect
                x={boardX + boardW / 2 - 26}
                y={boardY + boardH - 18}
                width={52}
                height={24}
                rx={3}
                fill="#334155"
                stroke="#94a3b8"
              />
              <text
                x={boardX + boardW / 2}
                y={boardY + boardH - 3}
                textAnchor="middle"
                fill="#f8fafc"
                fontSize="9"
                fontFamily="ui-monospace, monospace"
              >
                USB
              </text>

              {/* Header pins */}
              {leftPins.map((pin) => renderPinRow(pin, true))}
              {rightPins.map((pin) => renderPinRow(pin, false))}
            </svg>
          </div>
        </div>
      )}

      {activeTab === "matrix" && mcu && (
        <div className="panel-scroll matrix-stage">
          <div className="matrix-filters">
            {(
              [
                ["all", "Todos"],
                ["configured", "Configurados"],
                ["adc1", "ADC1 (Wi-Fi OK)"],
                ["adc2", "ADC2"],
                ["dac", "DAC"],
                ["touch", "Touch"],
                ["restricted", "Com restrições"],
              ] as [MatrixFilter, string][]
            ).map(([key, label]) => (
              <button
                key={key}
                className={`filter-pill ${filter === key ? "active" : ""}`}
                onClick={() => setFilter(key)}
              >
                {label}
              </button>
            ))}
          </div>

          <table className="gpio-table">
            <thead>
              <tr>
                <th>GPIO</th>
                <th>Pino Físico</th>
                <th>Modo Atual</th>
                <th>Capacidades</th>
                <th>Restrições</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {matrixRows.map((spec) => {
                const phys = board?.pins.find((p) => p.gpio === spec.gpio);
                const cfg = project.gpios[String(spec.gpio)];
                const diags = diagByGpio.get(spec.gpio) ?? [];
                const selected =
                  selection.kind === "gpio" && selection.gpio === spec.gpio;

                return (
                  <tr
                    key={spec.gpio}
                    className={selected ? "selected" : ""}
                    onClick={() => onSelect({ kind: "gpio", gpio: spec.gpio })}
                  >
                    <td className="mono strong">
                      GPIO{spec.gpio}
                      {cfg?.alias && <span className="alias-tag">{cfg.alias}</span>}
                    </td>
                    <td className="mono">
                      {phys ? `P${phys.physical_pin} (${phys.label})` : "Interno / não exposto"}
                    </td>
                    <td className="mono">
                      <span
                        className={`mode-badge ${
                          cfg && cfg.mode !== "unassigned" ? "assigned" : ""
                        }`}
                      >
                        {cfg?.mode ?? "unassigned"}
                      </span>
                    </td>
                    <td>
                      <div className="chip-row">
                        {spec.adc_channel && <span className="chip">{spec.adc_channel}</span>}
                        {spec.dac_channel && <span className="chip accent">{spec.dac_channel}</span>}
                        {spec.touch_channel && <span className="chip">{spec.touch_channel}</span>}
                        {spec.capabilities.includes("pwm") && <span className="chip">PWM</span>}
                        {spec.capabilities.includes("i2c") && <span className="chip">I2C</span>}
                        {spec.capabilities.includes("spi") && <span className="chip">SPI</span>}
                      </div>
                    </td>
                    <td>
                      <div className="chip-row">
                        {spec.restrictions.length === 0 ? (
                          <span className="muted">—</span>
                        ) : (
                          spec.restrictions.map((r) => (
                            <span
                              key={r}
                              className={`chip ${
                                r === "flash_reserved" || r === "input_only"
                                  ? "danger"
                                  : "warn"
                              }`}
                            >
                              {r}
                            </span>
                          ))
                        )}
                      </div>
                    </td>
                    <td>
                      {diags.some((d) => d.severity === "error") ? (
                        <span className="status-inline err">
                          <XCircle size={13} /> Erro
                        </span>
                      ) : diags.some((d) => d.severity === "warning") ? (
                        <span className="status-inline warn">
                          <AlertTriangle size={13} /> Aviso
                        </span>
                      ) : (
                        <span className="muted">OK</span>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}

      {activeTab === "blocks" && (
        <BlockEditorView
          workspace={workspace}
          catalog={catalog}
          activeGraphId={activeGraphId}
          selection={selection}
          onSelectGraph={onSelectGraph}
          onSelect={onSelect}
          onSaveGraph={onSaveGraph}
          onCreateGraph={onCreateGraph}
          onCreateVariable={onCreateVariable}
          onLog={onLog}
        />
      )}

      {activeTab === "cpp" && (
        <CodegenView
          workspace={workspace}
          building={building}
          onCompile={onCompile}
          onUpload={onUpload}
          onFocusBlock={onFocusBlock}
          onLog={onLog}
        />
      )}

      {activeTab === "schematic" && (
        <SchematicView
          workspace={workspace}
          componentsCatalog={componentsCatalog}
          selection={selection}
          onSelect={onSelect}
          onAddComponent={onAddComponent}
          onSaveSchematic={onSaveSchematic}
          onToggleWireVerified={onToggleWireVerified}
          onLog={onLog}
        />
      )}
    </main>
  );
};
