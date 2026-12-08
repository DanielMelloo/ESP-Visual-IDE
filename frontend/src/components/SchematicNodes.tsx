import React from "react";
import { Handle, Position, type Node, type NodeProps } from "@xyflow/react";
import { AlertTriangle, XCircle } from "lucide-react";
import type {
  BoardDefinition,
  ComponentDefinition,
  Diagnostic,
  GpioConfig,
  ProjectComponentInstance,
  SchematicNode,
} from "../types/ide";

export interface SchBoardData extends Record<string, unknown> {
  snode: SchematicNode;
  board: BoardDefinition | null;
  gpios: Record<string, GpioConfig>;
}

export interface SchComponentData extends Record<string, unknown> {
  snode: SchematicNode;
  instance?: ProjectComponentInstance;
  definition?: ComponentDefinition;
  diagnostics: Diagnostic[];
}

export interface SchRailData extends Record<string, unknown> {
  snode: SchematicNode;
}

export type SchBoardFlowNode = Node<SchBoardData, "schBoard">;
export type SchComponentFlowNode = Node<SchComponentData, "schComponent">;
export type SchRailFlowNode = Node<SchRailData, "schRail">;
export type AnySchematicFlowNode = SchBoardFlowNode | SchComponentFlowNode | SchRailFlowNode;

function terminalColor(kind: string): string {
  switch (kind) {
    case "power":
      return "#ef4444";
    case "gnd":
      return "#64748b";
    case "analog":
      return "#a855f7";
    case "i2c_sda":
    case "i2c_scl":
      return "#f59e0b";
    case "passive":
      return "#eab308";
    default:
      return "#38bdf8";
  }
}

const ComponentSvgSymbol: React.FC<{ symbol: string }> = ({ symbol }) => {
  switch (symbol) {
    case "led":
      return (
        <svg viewBox="0 0 80 38" className="sch-symbol">
          <line x1="6" y1="20" x2="26" y2="20" stroke="#94a3b8" strokeWidth="2" />
          <polygon points="26,10 26,30 48,20" fill="#ef444433" stroke="#ef4444" strokeWidth="2" />
          <line x1="48" y1="10" x2="48" y2="30" stroke="#ef4444" strokeWidth="2.5" />
          <line x1="48" y1="20" x2="74" y2="20" stroke="#94a3b8" strokeWidth="2" />
          <line x1="42" y1="7" x2="50" y2="2" stroke="#fca5a5" strokeWidth="1.5" />
          <line x1="49" y1="10" x2="57" y2="5" stroke="#fca5a5" strokeWidth="1.5" />
        </svg>
      );
    case "resistor":
      return (
        <svg viewBox="0 0 80 34" className="sch-symbol">
          <line x1="4" y1="17" x2="18" y2="17" stroke="#94a3b8" strokeWidth="2" />
          <polyline
            points="18,17 23,9 30,25 37,9 44,25 51,9 58,25 62,17"
            fill="none"
            stroke="#eab308"
            strokeWidth="2.2"
          />
          <line x1="62" y1="17" x2="76" y2="17" stroke="#94a3b8" strokeWidth="2" />
        </svg>
      );
    case "button":
      return (
        <svg viewBox="0 0 80 34" className="sch-symbol">
          <line x1="6" y1="22" x2="26" y2="22" stroke="#94a3b8" strokeWidth="2" />
          <circle cx="26" cy="22" r="3" fill="#38bdf8" />
          <line x1="26" y1="20" x2="52" y2="10" stroke="#38bdf8" strokeWidth="2.2" />
          <circle cx="54" cy="22" r="3" fill="#38bdf8" />
          <line x1="54" y1="22" x2="74" y2="22" stroke="#94a3b8" strokeWidth="2" />
          <line x1="40" y1="3" x2="40" y2="13" stroke="#cbd5e1" strokeWidth="2" />
          <line x1="32" y1="3" x2="48" y2="3" stroke="#cbd5e1" strokeWidth="2" />
        </svg>
      );
    case "potentiometer":
      return (
        <svg viewBox="0 0 80 38" className="sch-symbol">
          <line x1="6" y1="22" x2="18" y2="22" stroke="#94a3b8" strokeWidth="2" />
          <rect x="18" y="15" width="44" height="14" rx="2" fill="#1e293b" stroke="#a855f7" strokeWidth="2" />
          <line x1="62" y1="22" x2="74" y2="22" stroke="#94a3b8" strokeWidth="2" />
          <line x1="40" y1="4" x2="40" y2="14" stroke="#a855f7" strokeWidth="2" />
          <polygon points="36,11 44,11 40,16" fill="#a855f7" />
        </svg>
      );
    case "relay":
      return (
        <svg viewBox="0 0 80 38" className="sch-symbol">
          <rect x="12" y="6" width="56" height="26" rx="4" fill="#1e293b" stroke="#f59e0b" strokeWidth="1.8" />
          <path d="M22,24 Q26,12 30,24 Q34,12 38,24" fill="none" stroke="#f59e0b" strokeWidth="2" />
          <line x1="48" y1="22" x2="60" y2="13" stroke="#38bdf8" strokeWidth="2" />
        </svg>
      );
    case "display":
      return (
        <svg viewBox="0 0 80 38" className="sch-symbol">
          <rect x="10" y="5" width="60" height="28" rx="4" fill="#091526" stroke="#38bdf8" strokeWidth="1.8" />
          <rect x="16" y="10" width="48" height="18" rx="2" fill="#0ea5e922" stroke="#38bdf8" strokeWidth="1" />
          <text x="40" y="22" textAnchor="middle" fill="#7dd3fc" fontSize="8" fontFamily="monospace">
            OLED I2C
          </text>
        </svg>
      );
    default:
      return (
        <svg viewBox="0 0 80 36" className="sch-symbol">
          <rect x="14" y="6" width="52" height="24" rx="4" fill="#162234" stroke="#14b8a6" strokeWidth="1.8" />
          <text x="40" y="21" textAnchor="middle" fill="#5eead4" fontSize="8.5" fontFamily="monospace">
            IC / MOD
          </text>
        </svg>
      );
  }
};

export const SchematicBoardNode: React.FC<NodeProps<SchBoardFlowNode>> = ({ data, selected }) => {
  const { snode, board, gpios } = data;
  const exposedGpios = (board?.pins ?? [])
    .filter((p) => p.kind === "gpio" && p.gpio !== null && p.gpio !== undefined)
    .sort((a, b) => (a.gpio as number) - (b.gpio as number));

  // Show power rails + configured/featured GPIOs cleanly on right side
  const featuredSet = new Set([2, 4, 5, 16, 17, 18, 19, 21, 22, 23, 25, 26, 32, 33, 34, 35]);
  const visiblePins = exposedGpios.filter(
    (p) =>
      featuredSet.has(p.gpio as number) ||
      (gpios[String(p.gpio)] && gpios[String(p.gpio)].mode !== "unassigned")
  );

  return (
    <div className={`sch-node sch-board-node ${selected ? "sch-selected" : ""}`}>
      <div className="sch-board-header">
        <span>{snode.label}</span>
        <small className="mono">3.3V Logic</small>
      </div>

      <div className="sch-board-section">Alimentação</div>
      {[
        { id: "power:3v3", label: "3V3 (3.3V)", color: "#ef4444" },
        { id: "power:5v", label: "VIN (5.0V)", color: "#f97316" },
        { id: "gnd", label: "GND (0V)", color: "#64748b" },
      ].map((rail) => (
        <div key={rail.id} className="sch-pin-row right">
          <span className="mono">{rail.label}</span>
          <Handle
            type="source"
            position={Position.Right}
            id={rail.id}
            className="sch-handle"
            style={{ background: rail.color }}
          />
        </div>
      ))}

      <div className="sch-board-section">GPIOs</div>
      <div className="sch-board-gpios">
        {visiblePins.map((pin) => {
          const g = pin.gpio as number;
          const cfg = gpios[String(g)];
          const active = cfg && cfg.mode !== "unassigned";
          const isOnboardLed = board?.onboard_components.some(
            (c) => c.kind === "led" && c.gpio === g
          );
          return (
            <div key={g} className="sch-pin-row right">
              <span className="mono">
                {isOnboardLed ? "★ " : ""}GPIO{g}
                {cfg?.alias ? ` · ${cfg.alias}` : isOnboardLed ? " · LED Onboard" : ` (${pin.label})`}
              </span>
              <Handle
                type="source"
                position={Position.Right}
                id={`gpio:${g}`}
                className="sch-handle"
                style={{ background: active ? "#38bdf8" : "#22c55e" }}
              />
            </div>
          );
        })}
      </div>
    </div>
  );
};

export const SchematicComponentNode: React.FC<NodeProps<SchComponentFlowNode>> = ({
  data,
  selected,
}) => {
  const { snode, definition, diagnostics } = data;
  const hasErr = diagnostics.some((d) => d.severity === "error");
  const hasWarn = !hasErr && diagnostics.some((d) => d.severity === "warning");
  const terminals = definition?.terminals ?? [];

  return (
    <div
      className={`sch-node sch-comp-node ${selected ? "sch-selected" : ""} ${
        hasErr ? "vblock-error" : hasWarn ? "vblock-warn" : ""
      }`}
    >
      <div className="sch-comp-header">
        <span>{snode.label}</span>
        {hasErr && (
          <span className="vblock-status err" title={diagnostics[0]?.message}>
            <XCircle size={13} />
          </span>
        )}
        {hasWarn && (
          <span className="vblock-status warn" title={diagnostics[0]?.message}>
            <AlertTriangle size={13} />
          </span>
        )}
      </div>

      <ComponentSvgSymbol symbol={definition?.symbol ?? "generic"} />

      <div className="sch-term-list">
        {terminals.map((term, idx) => {
          const isRight = idx % 2 === 1;
          return (
            <div
              key={term.id}
              className={`sch-pin-row ${isRight ? "right" : "left"}`}
            >
              {!isRight && (
                <Handle
                  type="source"
                  position={Position.Left}
                  id={term.id}
                  className="sch-handle"
                  style={{ background: terminalColor(term.kind) }}
                />
              )}
              <span className="mono">{term.label}</span>
              {isRight && (
                <Handle
                  type="source"
                  position={Position.Right}
                  id={term.id}
                  className="sch-handle"
                  style={{ background: terminalColor(term.kind) }}
                />
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
};

export const SchematicRailNode: React.FC<NodeProps<SchRailFlowNode>> = ({ data, selected }) => {
  const { snode } = data;
  const isGnd = snode.kind === "gnd_rail";
  const color = isGnd ? "#64748b" : snode.voltage_v && snode.voltage_v >= 4.5 ? "#f97316" : "#ef4444";

  return (
    <div
      className={`sch-node sch-rail-node ${selected ? "sch-selected" : ""}`}
      style={{ borderColor: color }}
    >
      <Handle
        type="source"
        position={Position.Left}
        id={isGnd ? "gnd" : "out"}
        className="sch-handle"
        style={{ background: color }}
      />
      <span className="mono strong" style={{ color }}>
        {snode.label}
      </span>
    </div>
  );
};
