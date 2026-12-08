import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  Background,
  BackgroundVariant,
  ConnectionMode,
  Controls,
  MiniMap,
  ReactFlow,
  addEdge,
  type Connection,
  type Edge,
  type NodeTypes,
  type OnEdgesChange,
  type OnNodesChange,
} from "@xyflow/react";
import {
  CheckCircle2,
  CircleDashed,
  PanelLeftClose,
  PanelLeftOpen,
  Plus,
  Search,
  Zap,
} from "lucide-react";
import { usePersistedBool, usePersistedNumber } from "../hooks/usePanelLayout";
import { ResizeHandle } from "./ResizeHandle";
import type {
  ComponentDefinition,
  Diagnostic,
  SchematicNode,
  SchematicWire,
  SelectionTarget,
  WorkspaceSnapshot,
} from "../types/ide";
import {
  SchematicBoardNode,
  SchematicComponentNode,
  SchematicRailNode,
  type AnySchematicFlowNode,
} from "./SchematicNodes";

interface SchematicViewProps {
  workspace: WorkspaceSnapshot;
  componentsCatalog: ComponentDefinition[];
  selection: SelectionTarget;
  onSelect: (target: SelectionTarget) => void;
  onAddComponent: (componentId: string) => Promise<void>;
  onSaveSchematic: (nodes: SchematicNode[], wires: SchematicWire[]) => Promise<void>;
  onToggleWireVerified: (wireId: string, verified: boolean) => Promise<void>;
  onLog: (msg: string) => void;
}

function wireColor(wire: SchematicWire): string {
  if (wire.wire_kind === "power") return "#ef4444";
  if (wire.wire_kind === "gnd") return "#94a3b8";
  return wire.physical_verified ? "#22c55e" : "#38bdf8";
}

function inferWireKind(fromTerm: string, toTerm: string): "power" | "gnd" | "signal" {
  const joined = `${fromTerm} ${toTerm}`.toLowerCase();
  if (joined.includes("gnd") || joined.includes("cathode")) return "gnd";
  if (joined.includes("power") || joined.includes("vcc") || joined.includes("3v3") || joined.includes("5v")) {
    return "power";
  }
  return "signal";
}

export const SchematicView: React.FC<SchematicViewProps> = ({
  workspace,
  componentsCatalog,
  selection,
  onSelect,
  onAddComponent,
  onSaveSchematic,
  onToggleWireVerified,
  onLog,
}) => {
  const [search, setSearch] = useState("");
  const [libWidth, resizeLib, resetLib] = usePersistedNumber("espide.compLibWidth", 235, 170, 440);
  const [libCollapsed, setLibCollapsed] = usePersistedBool("espide.compLibCollapsed", false);
  const { project, board, validation } = workspace;
  const schematic = project.schematic;

  const compDefMap = useMemo(() => {
    const map = new Map<string, ComponentDefinition>();
    for (const c of componentsCatalog) map.set(c.id, c);
    return map;
  }, [componentsCatalog]);

  const diagByComp = useMemo(() => {
    const map = new Map<string, Diagnostic[]>();
    for (const d of validation.diagnostics) {
      if (d.target_kind === "component" && d.target_id) {
        const list = map.get(d.target_id) ?? [];
        list.push(d);
        map.set(d.target_id, list);
      }
    }
    return map;
  }, [validation.diagnostics]);

  const buildFlowNodes = useCallback((): AnySchematicFlowNode[] => {
    return schematic.nodes.map((snode) => {
      if (snode.kind === "board") {
        return {
          id: snode.id,
          type: "schBoard",
          position: { x: snode.position.x, y: snode.position.y },
          selected: selection.kind === "board",
          data: { snode, board, gpios: project.gpios },
        };
      }
      if (snode.kind === "power_rail" || snode.kind === "gnd_rail") {
        return {
          id: snode.id,
          type: "schRail",
          position: { x: snode.position.x, y: snode.position.y },
          data: { snode },
        };
      }
      const inst = project.components.find((c) => c.id === snode.component_instance_id);
      const def = inst ? compDefMap.get(inst.component_id) : undefined;
      return {
        id: snode.id,
        type: "schComponent",
        position: { x: snode.position.x, y: snode.position.y },
        selected:
          selection.kind === "component" &&
          Boolean(inst) &&
          selection.instanceId === inst?.id,
        data: {
          snode,
          instance: inst,
          definition: def,
          diagnostics: inst ? diagByComp.get(inst.id) ?? [] : [],
        },
      };
    });
  }, [schematic.nodes, selection, board, project.gpios, project.components, compDefMap, diagByComp]);

  const buildFlowEdges = useCallback((): Edge[] => {
    return schematic.wires.map((w) => {
      const selected = selection.kind === "wire" && selection.wireId === w.id;
      const color = wireColor(w);
      return {
        id: w.id,
        source: w.from_node,
        sourceHandle: w.from_terminal,
        target: w.to_node,
        targetHandle: w.to_terminal,
        selected,
        label: w.physical_verified
          ? `✓ ${w.net_label || "Verificado"}`
          : `${w.net_label || "Planejado"}`,
        labelStyle: {
          fill: w.physical_verified ? "#86efac" : "#cbd5e1",
          fontSize: 10,
          fontFamily: "ui-monospace, monospace",
        },
        labelBgStyle: {
          fill: "#0f172a",
          fillOpacity: 0.88,
        },
        style: {
          stroke: selected ? "#facc15" : color,
          strokeWidth: w.physical_verified ? 3 : 2,
          strokeDasharray: w.physical_verified ? undefined : "6 4",
        },
        data: { wire: w },
      };
    });
  }, [schematic.wires, selection]);

  const [rfNodes, setRfNodes] = useState<AnySchematicFlowNode[]>(() => buildFlowNodes());
  const [rfEdges, setRfEdges] = useState<Edge[]>(() => buildFlowEdges());

  useEffect(() => {
    setRfNodes(buildFlowNodes());
    setRfEdges(buildFlowEdges());
  }, [buildFlowNodes, buildFlowEdges]);

  const nodeTypes: NodeTypes = useMemo(
    () => ({
      schBoard: SchematicBoardNode,
      schComponent: SchematicComponentNode,
      schRail: SchematicRailNode,
    }),
    []
  );

  const persistSchematic = useCallback(
    (nextNodes: AnySchematicFlowNode[], nextEdges: Edge[]) => {
      const modelNodes: SchematicNode[] = nextNodes.map((n) => ({
        ...(n.data as { snode: SchematicNode }).snode,
        position: { x: Math.round(n.position.x), y: Math.round(n.position.y) },
      }));
      const modelWires: SchematicWire[] = nextEdges.map((e) => {
        const existing = (e.data as { wire?: SchematicWire } | undefined)?.wire;
        return {
          id: e.id,
          from_node: e.source,
          from_terminal: e.sourceHandle ?? "",
          to_node: e.target,
          to_terminal: e.targetHandle ?? "",
          wire_kind: existing?.wire_kind ?? inferWireKind(e.sourceHandle ?? "", e.targetHandle ?? ""),
          net_label: existing?.net_label ?? "",
          physical_verified: existing?.physical_verified ?? false,
          notes: existing?.notes ?? "",
        };
      });
      void onSaveSchematic(modelNodes, modelWires);
    },
    [onSaveSchematic]
  );

  const onNodesChange: OnNodesChange<AnySchematicFlowNode> = useCallback(
    (changes) => {
      setRfNodes((curr) => {
        const updated = changes.applyTo(curr);
        if (updated.length < curr.length) {
          const remainingIds = new Set(updated.map((n) => n.id));
          setRfEdges((currEdges) => {
            const clean = currEdges.filter(
              (e) => remainingIds.has(e.source) && remainingIds.has(e.target)
            );
            persistSchematic(updated, clean);
            return clean;
          });
        }
        return updated;
      });
    },
    [persistSchematic]
  );

  const onEdgesChange: OnEdgesChange<Edge> = useCallback(
    (changes) => {
      setRfEdges((curr) => {
        const updated = changes.applyTo(curr);
        if (updated.length < curr.length) {
          persistSchematic(rfNodes, updated);
        }
        return updated;
      });
    },
    [persistSchematic, rfNodes]
  );

  const onConnect = useCallback(
    (conn: Connection) => {
      if (!conn.source || !conn.target || conn.source === conn.target) return;
      const wireId = `w_${Date.now().toString(36)}_${Math.floor(Math.random() * 999)}`;
      const kind = inferWireKind(conn.sourceHandle ?? "", conn.targetHandle ?? "");
      const wire: SchematicWire = {
        id: wireId,
        from_node: conn.source,
        from_terminal: conn.sourceHandle ?? "",
        to_node: conn.target,
        to_terminal: conn.targetHandle ?? "",
        wire_kind: kind,
        net_label: "",
        physical_verified: false,
        notes: "",
      };
      setRfEdges((curr) => {
        const next = addEdge(
          {
            ...conn,
            id: wireId,
            label: "Planejado",
            style: { stroke: wireColor(wire), strokeWidth: 2, strokeDasharray: "6 4" },
            data: { wire },
          },
          curr
        );
        persistSchematic(rfNodes, next);
        return next;
      });
      onLog("Nova ligação desenhada no esquema (status: planejada, não verificada fisicamente).");
    },
    [persistSchematic, rfNodes, onLog]
  );

  const handleAddRail = (kind: "power_rail" | "gnd_rail", label: string, voltage: number) => {
    const offset = schematic.nodes.length * 24;
    const node: SchematicNode = {
      id: `sch_rail_${Date.now().toString(36)}`,
      kind,
      label,
      voltage_v: voltage,
      position: { x: 420 + (offset % 240), y: 60 + (offset % 180) },
    };
    void onSaveSchematic([...schematic.nodes, node], schematic.wires);
    onLog(`Barramento '${label}' adicionado ao esquema.`);
  };

  const handleVerifyAllWires = async (verified: boolean) => {
    const nextWires = schematic.wires.map((w) => ({ ...w, physical_verified: verified }));
    await onSaveSchematic(schematic.nodes, nextWires);
    onLog(
      verified
        ? "Todas as ligações do esquema foram marcadas como fisicamente verificadas."
        : "Ligações do esquema revertidas para estado planejado."
    );
  };

  const filteredCatalog = useMemo(() => {
    const q = search.trim().toLowerCase();
    return componentsCatalog.filter(
      (c) =>
        !q ||
        c.name.toLowerCase().includes(q) ||
        c.category.toLowerCase().includes(q) ||
        c.model.toLowerCase().includes(q)
    );
  }, [componentsCatalog, search]);

  const verifiedCount = schematic.wires.filter((w) => w.physical_verified).length;
  const selectedWire =
    selection.kind === "wire"
      ? schematic.wires.find((w) => w.id === selection.wireId)
      : undefined;

  return (
    <div
      className="block-editor-layout"
      style={{
        gridTemplateColumns: libCollapsed ? "32px 1fr" : `${libWidth}px 5px 1fr`,
      }}
    >
      {libCollapsed ? (
        <div className="block-library panel-collapsed-rail">
          <button
            className="icon-btn"
            onClick={() => setLibCollapsed(false)}
            title="Expandir Catálogo de Componentes"
          >
            <PanelLeftOpen size={14} />
          </button>
          <button
            className="collapsed-rail-label"
            onClick={() => setLibCollapsed(false)}
            title="Expandir Catálogo de Componentes"
          >
            COMPONENTES
          </button>
        </div>
      ) : (
        <>
          <div className="block-library">
            <div className="library-header">
              <span>CATÁLOGO DE COMPONENTES</span>
              <button
                className="icon-btn"
                onClick={() => setLibCollapsed(true)}
                title="Recolher Catálogo de Componentes"
              >
                <PanelLeftClose size={13} />
              </button>
            </div>
            <div className="tree-search">
              <Search size={13} />
              <input
                type="text"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="LED, resistor, botão, sensor..."
              />
            </div>

            <div className="panel-scroll library-scroll">
              <div className="lib-group">
                <div className="lib-group-title">
                  <Zap size={12} /> Barramentos / Energia
                </div>
                <div className="rail-btn-row">
                  <button
                    className="lib-block-btn"
                    onClick={() => handleAddRail("power_rail", "3V3 (3.3V)", 3.3)}
                  >
                    <Plus size={11} /> <span>3V3</span>
                  </button>
                  <button
                    className="lib-block-btn"
                    onClick={() => handleAddRail("power_rail", "5V (VIN)", 5.0)}
                  >
                    <Plus size={11} /> <span>5V</span>
                  </button>
                  <button
                    className="lib-block-btn"
                    onClick={() => handleAddRail("gnd_rail", "GND (0V)", 0.0)}
                  >
                    <Plus size={11} /> <span>GND</span>
                  </button>
                </div>
              </div>

              <div className="lib-group">
                <div className="lib-group-title">Componentes ({filteredCatalog.length})</div>
                {filteredCatalog.map((comp) => (
                  <button
                    key={comp.id}
                    className="lib-block-btn"
                    onClick={() => void onAddComponent(comp.id)}
                    title={comp.description}
                  >
                    <Plus size={12} />
                    <div className="lib-block-text">
                      <span>{comp.name}</span>
                      <small className="mono">
                        {comp.category}
                        {comp.electrical_limits.nominal_voltage_v
                          ? ` · ${comp.electrical_limits.nominal_voltage_v}V`
                          : ""}
                        {comp.electrical_limits.resistance_ohms
                          ? ` · ${comp.electrical_limits.resistance_ohms}Ω`
                          : ""}
                      </small>
                    </div>
                  </button>
                ))}
              </div>
            </div>
          </div>
          <ResizeHandle orientation="vertical" direction={1} onDelta={resizeLib} onReset={resetLib} />
        </>
      )}

      <div className="block-canvas-col">
        <div className="graph-toolbar">
          <div className="conn-legend">
            <span>
              <CircleDashed size={12} color="#38bdf8" /> Tracejado = Planejado no projeto
            </span>
            <span>
              <CheckCircle2 size={12} color="#22c55e" /> Sólido = Montagem física confirmada (
              {verifiedCount}/{schematic.wires.length})
            </span>
          </div>

          <div className="graph-toolbar-right">
            {selectedWire && (
              <button
                className={selectedWire.physical_verified ? "btn-ghost small-btn" : "btn-accent small-btn"}
                onClick={() =>
                  void onToggleWireVerified(selectedWire.id, !selectedWire.physical_verified)
                }
              >
                <CheckCircle2 size={12} />
                <span>
                  {selectedWire.physical_verified
                    ? "Desmarcar fio físico"
                    : "Confirmar fio físico"}
                </span>
              </button>
            )}
            {schematic.wires.length > 0 && (
              <button
                className="btn-ghost small-btn"
                onClick={() =>
                  void handleVerifyAllWires(verifiedCount < schematic.wires.length)
                }
              >
                {verifiedCount < schematic.wires.length
                  ? "Confirmar todos"
                  : "Marcar todos planejados"}
              </button>
            )}
          </div>
        </div>

        <div className="rf-container">
          <ReactFlow
            nodes={rfNodes}
            edges={rfEdges}
            nodeTypes={nodeTypes}
            connectionMode={ConnectionMode.Loose}
            onNodesChange={onNodesChange}
            onEdgesChange={onEdgesChange}
            onNodeDragStop={() => persistSchematic(rfNodes, rfEdges)}
            onConnect={onConnect}
            onNodeClick={(_, node) => {
              const snode = (node.data as { snode: SchematicNode }).snode;
              if (snode.kind === "board") {
                onSelect({ kind: "board" });
              } else if (snode.kind === "component" && snode.component_instance_id) {
                onSelect({ kind: "component", instanceId: snode.component_instance_id });
              }
            }}
            onEdgeClick={(_, edge) => onSelect({ kind: "wire", wireId: edge.id })}
            onPaneClick={() => onSelect({ kind: "project" })}
            fitView
            deleteKeyCode={["Backspace", "Delete"]}
            proOptions={{ hideAttribution: true }}
          >
            <Background variant={BackgroundVariant.Lines} gap={22} size={1} color="#172234" />
            <Controls />
            <MiniMap
              nodeColor="#1e3a5f"
              maskColor="rgba(11, 16, 23, 0.72)"
              style={{ background: "#101722", border: "1px solid #223044" }}
            />
          </ReactFlow>
        </div>
      </div>
    </div>
  );
};
