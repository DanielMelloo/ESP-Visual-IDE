import React from "react";
import { Handle, Position, type Node, type NodeProps } from "@xyflow/react";
import { AlertTriangle, XCircle } from "lucide-react";
import type {
  BlockCategory,
  BlockDefinition,
  BlockNode,
  DataType,
  Diagnostic,
  GpioConfig,
  PortDefinition,
  PortKind,
  ProjectVariable,
} from "../types/ide";

export interface VisualBlockNodeData extends Record<string, unknown> {
  blockNode: BlockNode;
  definition?: BlockDefinition;
  diagnostics: Diagnostic[];
  gpios: Record<string, GpioConfig>;
  variables: ProjectVariable[];
}

export type VisualFlowNode = Node<VisualBlockNodeData, "visualBlock">;

const CATEGORY_COLORS: Record<BlockCategory, string> = {
  entry: "#6366f1",
  hardware: "#14b8a6",
  gpio: "#22c55e",
  logic: "#f59e0b",
  data: "#38bdf8",
  time: "#a855f7",
  communication: "#ec4899",
  modules: "#64748b",
};

export function getPortColor(kind: PortKind, dataType?: DataType | null): string {
  if (kind === "exec") return "#f8fafc";
  if (kind === "gpio_ref") return "#22c55e";
  if (kind === "component_ref") return "#f59e0b";
  switch (dataType) {
    case "int":
      return "#38bdf8";
    case "float":
      return "#06b6d4";
    case "bool":
      return "#f43f5e";
    case "string":
      return "#c084fc";
    default:
      return "#94a3b8";
  }
}

function summarizeBlock(
  node: BlockNode,
  gpios: Record<string, GpioConfig>,
  variables: ProjectVariable[]
): string[] {
  const chips: string[] = [];
  const props = node.properties ?? {};

  if (node.type === "hardware.onboard_led_set") {
    chips.push(props.state === "OFF" ? "LED ONBOARD · OFF" : "LED ONBOARD · ON");
  }
  if (node.type === "hardware.onboard_led_ref") {
    chips.push("LED ONBOARD");
  }
  if (props.gpio !== undefined && props.gpio !== null && props.gpio !== "") {
    const g = Number(props.gpio);
    const alias = gpios[String(g)]?.alias;
    chips.push(alias ? `GPIO${g} (${alias})` : `GPIO${g}`);
  }
  if (props.variable_id) {
    const found = variables.find((v) => v.id === String(props.variable_id));
    chips.push(found ? `${found.name}: ${found.data_type}` : `?var`);
  }
  if (node.type === "gpio.configure" && props.mode) chips.push(String(props.mode));
  if (node.type === "gpio.digital_write" && props.level) chips.push(String(props.level));
  if (node.type === "gpio.pwm_write" && props.duty !== undefined)
    chips.push(`duty ${props.duty}`);
  if (node.type === "gpio.dac_write" && props.value !== undefined)
    chips.push(`dac ${props.value}`);
  if (node.type === "time.delay" && props.ms !== undefined) chips.push(`${props.ms} ms`);
  if (node.type === "comm.serial_begin" && props.baud_rate)
    chips.push(`${props.baud_rate} bps`);
  if (node.type === "comm.serial_print" && props.text)
    chips.push(`"${String(props.text).slice(0, 18)}"`);
  if (node.type === "logic.compare" && props.operator)
    chips.push(`${props.operator} ${props.b_literal ?? ""}`);
  if (node.type === "logic.boolean_op" && props.operator) chips.push(String(props.operator));
  if (node.type === "logic.repeat" && props.count !== undefined) chips.push(`${props.count}x`);
  if (node.type === "logic.call_function" && props.function_name) {
    chips.push(`${props.function_name}(${props.args ? String(props.args).slice(0, 14) : ""})`);
  }
  if (node.type === "logic.cpp_block" && props.summary) {
    chips.push(String(props.summary).slice(0, 26));
  }
  if (node.type === "data.math" && props.operator)
    chips.push(`${props.operator} ${props.b_literal ?? ""}`);
  if (node.type === "data.const_number" && props.value !== undefined)
    chips.push(`${props.value}${props.as_int === false ? "f" : ""}`);
  if (node.type === "data.const_bool" && props.value !== undefined)
    chips.push(props.value ? "true" : "false");
  if (node.type === "data.const_string" && props.value !== undefined)
    chips.push(`"${String(props.value).slice(0, 16)}"`);

  return chips;
}

export const VisualBlockNode: React.FC<NodeProps<VisualFlowNode>> = ({ data, selected }) => {
  const { blockNode, definition, diagnostics, gpios, variables } = data;
  const headerColor = definition ? CATEGORY_COLORS[definition.category] : "#64748b";
  const hasError = diagnostics.some((d) => d.severity === "error");
  const hasWarn = !hasError && diagnostics.some((d) => d.severity === "warning");

  const inputs: PortDefinition[] = (definition?.ports ?? []).filter(
    (p) => p.direction === "input"
  );
  const outputs: PortDefinition[] = (definition?.ports ?? []).filter(
    (p) => p.direction === "output"
  );
  const maxRows = Math.max(inputs.length, outputs.length, 1);
  const summary = summarizeBlock(blockNode, gpios, variables);

  return (
    <div
      className={`vblock ${selected ? "vblock-selected" : ""} ${
        hasError ? "vblock-error" : hasWarn ? "vblock-warn" : ""
      }`}
    >
      <div
        className="vblock-header"
        style={{
          borderTopColor: headerColor,
          background: `linear-gradient(90deg, ${headerColor}28 0%, #141d2b 100%)`,
        }}
      >
        <span className="vblock-title">
          {blockNode.label || definition?.title || blockNode.type}
        </span>
        {hasError && (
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

      {summary.length > 0 && (
        <div className="vblock-summary">
          {summary.map((s, idx) => (
            <span key={idx} className="vblock-chip mono">
              {s}
            </span>
          ))}
        </div>
      )}

      <div className="vblock-ports">
        {Array.from({ length: maxRows }).map((_, idx) => {
          const inp = inputs[idx];
          const out = outputs[idx];
          return (
            <div key={idx} className="vblock-port-row">
              <div className="vblock-port-col left">
                {inp && (
                  <>
                    <Handle
                      type="target"
                      position={Position.Left}
                      id={inp.id}
                      className={`port-handle kind-${inp.kind}`}
                      style={{
                        background: getPortColor(inp.kind, inp.data_type),
                      }}
                    />
                    <span className="port-label">
                      {inp.label}
                      {inp.required ? " *" : ""}
                    </span>
                  </>
                )}
              </div>
              <div className="vblock-port-col right">
                {out && (
                  <>
                    <span className="port-label">{out.label}</span>
                    <Handle
                      type="source"
                      position={Position.Right}
                      id={out.id}
                      className={`port-handle kind-${out.kind}`}
                      style={{
                        background: getPortColor(out.kind, out.data_type),
                      }}
                    />
                  </>
                )}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
};
