import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  Background,
  BackgroundVariant,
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
import "@xyflow/react/dist/style.css";
import {
  PanelLeftClose,
  PanelLeftOpen,
  Plus,
  Search,
  Trash2,
  Variable,
  AlertTriangle,
  XCircle,
} from "lucide-react";
import { usePersistedBool, usePersistedNumber } from "../hooks/usePanelLayout";
import { ResizeHandle } from "./ResizeHandle";
import type {
  BlockCategory,
  BlockDefinition,
  BlockNode,
  DataType,
  Diagnostic,
  GraphContainer,
  GraphEdge,
  PortKind,
  SelectionTarget,
  WorkspaceSnapshot,
} from "../types/ide";
import {
  VisualBlockNode,
  getPortColor,
  type VisualFlowNode,
} from "./VisualBlockNode";

interface BlockEditorViewProps {
  workspace: WorkspaceSnapshot;
  catalog: BlockDefinition[];
  activeGraphId: string;
  selection: SelectionTarget;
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
  onLog: (msg: string) => void;
}

const CATEGORY_LABELS: Record<BlockCategory, string> = {
  entry: "Entrada",
  hardware: "Hardware / Pinos",
  gpio: "GPIO",
  logic: "Lógica",
  data: "Dados & Variáveis",
  time: "Tempo",
  communication: "Comunicação",
  modules: "Módulos",
};

const CATEGORY_ORDER: BlockCategory[] = [
  "hardware",
  "gpio",
  "logic",
  "data",
  "time",
  "communication",
  "modules",
  "entry",
];

function getAllGraphs(workspace: WorkspaceSnapshot): GraphContainer[] {
  const g = workspace.project.graphs;
  return [g.setup, g.loop, ...g.events, ...g.interrupts, ...g.timers, ...g.functions];
}

function edgeStyleFor(kind: PortKind, color: string) {
  if (kind === "exec") {
    return { stroke: "#f8fafc", strokeWidth: 2.5 };
  }
  if (kind === "gpio_ref") {
    return { stroke: "#22c55e", strokeWidth: 2, strokeDasharray: "5 3" };
  }
  return { stroke: color, strokeWidth: 2 };
}

export const BlockEditorView: React.FC<BlockEditorViewProps> = ({
  workspace,
  catalog,
  activeGraphId,
  selection,
  onSelectGraph,
  onSelect,
  onSaveGraph,
  onCreateGraph,
  onCreateVariable,
  onLog,
}) => {
  const [search, setSearch] = useState("");
  const [libWidth, resizeLib, resetLib] = usePersistedNumber("espide.blockLibWidth", 235, 170, 440);
  const [libCollapsed, setLibCollapsed] = usePersistedBool("espide.blockLibCollapsed", false);
  const [newVarName, setNewVarName] = useState("");
  const [newVarType, setNewVarType] = useState<DataType>("int");
  const [newVarInit, setNewVarInit] = useState("0");
  const [showNewGraph, setShowNewGraph] = useState(false);
  const [newGraphName, setNewGraphName] = useState("");
  const [newGraphKind, setNewGraphKind] = useState<"event" | "interrupt" | "timer" | "function">(
    "function"
  );

  const catalogMap = useMemo(() => {
    const map = new Map<string, BlockDefinition>();
    for (const def of catalog) map.set(def.type, def);
    return map;
  }, [catalog]);

  const allGraphs = useMemo(() => getAllGraphs(workspace), [workspace]);
  const activeGraph = useMemo(
    () => allGraphs.find((g) => g.id === activeGraphId) ?? workspace.project.graphs.setup,
    [allGraphs, activeGraphId, workspace.project.graphs.setup]
  );

  const diagByNode = useMemo(() => {
    const map = new Map<string, Diagnostic[]>();
    for (const d of workspace.validation.diagnostics) {
      if (d.graph_id === activeGraph.id && d.node_id) {
        const list = map.get(d.node_id) ?? [];
        list.push(d);
        map.set(d.node_id, list);
      }
    }
    return map;
  }, [workspace.validation.diagnostics, activeGraph.id]);

  const diagByEdge = useMemo(() => {
    const map = new Map<string, Diagnostic[]>();
    for (const d of workspace.validation.diagnostics) {
      if (d.graph_id === activeGraph.id && d.edge_id) {
        const list = map.get(d.edge_id) ?? [];
        list.push(d);
        map.set(d.edge_id, list);
      }
    }
    return map;
  }, [workspace.validation.diagnostics, activeGraph.id]);

  const buildFlowNodes = useCallback(
    (graph: GraphContainer): VisualFlowNode[] =>
      graph.nodes.map((node) => ({
        id: node.id,
        type: "visualBlock",
        position: { x: node.position.x, y: node.position.y },
        selected:
          selection.kind === "block" &&
          selection.graphId === graph.id &&
          selection.nodeId === node.id,
        data: {
          blockNode: node,
          definition: catalogMap.get(node.type),
          diagnostics: diagByNode.get(node.id) ?? [],
          gpios: workspace.project.gpios,
          variables: workspace.project.variables,
        },
      })),
    [catalogMap, diagByNode, selection, workspace.project.gpios, workspace.project.variables]
  );

  const buildFlowEdges = useCallback(
    (graph: GraphContainer): Edge[] => {
      const nodeMap = new Map(graph.nodes.map((n) => [n.id, n]));
      return graph.edges.map((edge) => {
        const srcNode = nodeMap.get(edge.source_node);
        const srcDef = srcNode ? catalogMap.get(srcNode.type) : undefined;
        const srcPort = srcDef?.ports.find((p) => p.id === edge.source_port);
        const hasErr = (diagByEdge.get(edge.id) ?? []).some((d) => d.severity === "error");
        const color = hasErr
          ? "#ef4444"
          : getPortColor(edge.kind, srcPort?.data_type ?? null);
        return {
          id: edge.id,
          source: edge.source_node,
          sourceHandle: edge.source_port,
          target: edge.target_node,
          targetHandle: edge.target_port,
          animated: edge.kind === "exec" || hasErr,
          style: hasErr ? { stroke: "#ef4444", strokeWidth: 3 } : edgeStyleFor(edge.kind, color),
          data: { kind: edge.kind },
        };
      });
    },
    [catalogMap, diagByEdge]
  );

  const [rfNodes, setRfNodes] = useState<VisualFlowNode[]>(() => buildFlowNodes(activeGraph));
  const [rfEdges, setRfEdges] = useState<Edge[]>(() => buildFlowEdges(activeGraph));

  useEffect(() => {
    setRfNodes(buildFlowNodes(activeGraph));
    setRfEdges(buildFlowEdges(activeGraph));
  }, [activeGraph, buildFlowNodes, buildFlowEdges]);

  const nodeTypes: NodeTypes = useMemo(() => ({ visualBlock: VisualBlockNode }), []);

  const persistGraph = useCallback(
    (nextNodes: VisualFlowNode[], nextEdges: Edge[]) => {
      const modelNodes: BlockNode[] = nextNodes.map((n) => ({
        ...n.data.blockNode,
        position: { x: Math.round(n.position.x), y: Math.round(n.position.y) },
      }));
      const modelEdges: GraphEdge[] = nextEdges.map((e) => {
        const srcNode = modelNodes.find((n) => n.id === e.source);
        const srcDef = srcNode ? catalogMap.get(srcNode.type) : undefined;
        const srcPort = srcDef?.ports.find((p) => p.id === e.sourceHandle);
        const kind: PortKind =
          ((e.data as { kind?: PortKind } | undefined)?.kind ?? srcPort?.kind ?? "exec");
        return {
          id: e.id,
          source_node: e.source,
          source_port: e.sourceHandle ?? "",
          target_node: e.target,
          target_port: e.targetHandle ?? "",
          kind,
        };
      });
      void onSaveGraph(activeGraph.id, modelNodes, modelEdges);
    },
    [activeGraph.id, catalogMap, onSaveGraph]
  );

  const onNodesChange: OnNodesChange<VisualFlowNode> = useCallback(
    (changes) => {
      setRfNodes((curr) => {
        const updated = changes.applyTo(curr);
        if (updated.length < curr.length) {
          const remainingIds = new Set(updated.map((n) => n.id));
          setRfEdges((currEdges) => {
            const cleanEdges = currEdges.filter(
              (e) => remainingIds.has(e.source) && remainingIds.has(e.target)
            );
            persistGraph(updated, cleanEdges);
            return cleanEdges;
          });
        }
        return updated;
      });
    },
    [persistGraph]
  );

  const onNodeDragStop = useCallback(() => {
    persistGraph(rfNodes, rfEdges);
  }, [persistGraph, rfNodes, rfEdges]);

  const onEdgesChange: OnEdgesChange<Edge> = useCallback(
    (changes) => {
      setRfEdges((curr) => {
        const updated = changes.applyTo(curr);
        if (updated.length < curr.length) {
          persistGraph(rfNodes, updated);
        }
        return updated;
      });
    },
    [persistGraph, rfNodes]
  );

  const isValidConnection = useCallback(
    (conn: Connection | Edge): boolean => {
      if (!conn.source || !conn.target || !conn.sourceHandle || !conn.targetHandle) return false;
      if (conn.source === conn.target) return false;
      const srcNode = rfNodes.find((n) => n.id === conn.source);
      const tgtNode = rfNodes.find((n) => n.id === conn.target);
      const srcPort = srcNode?.data.definition?.ports.find((p) => p.id === conn.sourceHandle);
      const tgtPort = tgtNode?.data.definition?.ports.find((p) => p.id === conn.targetHandle);
      if (!srcPort || !tgtPort) return false;
      if (srcPort.direction !== "output" || tgtPort.direction !== "input") return false;
      // Enforce connection kind separation (exec / data / gpio_ref / component_ref)
      if (srcPort.kind !== tgtPort.kind) return false;
      return true;
    },
    [rfNodes]
  );

  const onConnect = useCallback(
    (connection: Connection) => {
      if (!isValidConnection(connection)) {
        onLog("Conexão rejeitada: tipos de porta incompatíveis (exec, data, gpio_ref).");
        return;
      }
      const srcNode = rfNodes.find((n) => n.id === connection.source);
      const tgtNode = rfNodes.find((n) => n.id === connection.target);
      const srcPort = srcNode?.data.definition?.ports.find((p) => p.id === connection.sourceHandle);
      const tgtPort = tgtNode?.data.definition?.ports.find((p) => p.id === connection.targetHandle);
      if (!srcPort || !tgtPort) return;

      const edgeId = `e_${Date.now()}_${Math.floor(Math.random() * 1000)}`;
      const color = getPortColor(srcPort.kind, srcPort.data_type);

      setRfEdges((curr) => {
        // Respect single-connection ports by replacing prior edge on same handle
        const filtered = curr.filter((e) => {
          if (!srcPort.multiple && e.source === connection.source && e.sourceHandle === connection.sourceHandle) {
            return false;
          }
          if (!tgtPort.multiple && e.target === connection.target && e.targetHandle === connection.targetHandle) {
            return false;
          }
          return true;
        });
        const next = addEdge(
          {
            ...connection,
            id: edgeId,
            animated: srcPort.kind === "exec",
            style: edgeStyleFor(srcPort.kind, color),
            data: { kind: srcPort.kind },
          },
          filtered
        );
        persistGraph(rfNodes, next);
        return next;
      });
    },
    [isValidConnection, onLog, persistGraph, rfNodes]
  );

  const handleAddBlock = (def: BlockDefinition) => {
    if (def.singleton_in_graph && activeGraph.nodes.some((n) => n.type === def.type)) {
      onLog(`O grafo '${activeGraph.name}' já possui um bloco '${def.title}'.`);
      return;
    }
    const defaults: Record<string, unknown> = {};
    for (const p of def.properties) {
      if (p.default !== undefined && p.default !== null) {
        defaults[p.key] = p.default;
      }
    }
    if (def.type === "data.var_get" || def.type === "data.var_set") {
      if (workspace.project.variables.length > 0) {
        defaults.variable_id = workspace.project.variables[0].id;
      }
    }
    const offset = activeGraph.nodes.length * 28;
    const newBlock: BlockNode = {
      id: `blk_${Date.now().toString(36)}_${Math.floor(Math.random() * 999)}`,
      type: def.type,
      properties: defaults,
      position: { x: 180 + (offset % 360), y: 120 + (offset % 220) },
      comment: "",
    };
    const nextNodes = [...activeGraph.nodes, newBlock];
    void onSaveGraph(activeGraph.id, nextNodes, activeGraph.edges).then(() => {
      onSelect({ kind: "block", graphId: activeGraph.id, nodeId: newBlock.id });
      onLog(`Bloco '${def.title}' adicionado em '${activeGraph.name}'.`);
    });
  };

  const handleDeleteSelected = () => {
    if (selection.kind !== "block" || selection.graphId !== activeGraph.id) return;
    const nextNodes = activeGraph.nodes.filter((n) => n.id !== selection.nodeId);
    const nextEdges = activeGraph.edges.filter(
      (e) => e.source_node !== selection.nodeId && e.target_node !== selection.nodeId
    );
    void onSaveGraph(activeGraph.id, nextNodes, nextEdges).then(() => {
      onSelect({ kind: "project" });
    });
  };

  const handleCreateVarSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = newVarName.trim();
    if (!trimmed) return;
    let parsed: unknown = newVarInit;
    if (newVarType === "int") parsed = Number.parseInt(newVarInit, 10) || 0;
    else if (newVarType === "float") parsed = Number.parseFloat(newVarInit) || 0;
    else if (newVarType === "bool") parsed = newVarInit === "true";
    try {
      await onCreateVariable({ name: trimmed, data_type: newVarType, initial_value: parsed });
      setNewVarName("");
      setNewVarInit(newVarType === "bool" ? "false" : newVarType === "string" ? "" : "0");
    } catch (err) {
      onLog(`Erro ao criar variável: ${err instanceof Error ? err.message : String(err)}`);
    }
  };

  const handleCreateGraphSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newGraphName.trim()) return;
    await onCreateGraph(newGraphName.trim(), newGraphKind);
    setNewGraphName("");
    setShowNewGraph(false);
  };

  const groupedCatalog = useMemo(() => {
    const q = search.trim().toLowerCase();
    return CATEGORY_ORDER.map((cat) => {
      const items = catalog.filter(
        (b) =>
          b.category === cat &&
          b.allowed_graphs.includes(activeGraph.kind) &&
          (!q ||
            b.title.toLowerCase().includes(q) ||
            b.type.toLowerCase().includes(q) ||
            b.description.toLowerCase().includes(q))
      );
      return { category: cat, items };
    }).filter((g) => g.items.length > 0);
  }, [catalog, search, activeGraph.kind]);

  const graphDiags = workspace.validation.diagnostics.filter((d) => d.graph_id === activeGraph.id);
  const graphErrCount = graphDiags.filter((d) => d.severity === "error").length;
  const graphWarnCount = graphDiags.filter((d) => d.severity === "warning").length;

  return (
    <div
      className="block-editor-layout"
      style={{
        gridTemplateColumns: libCollapsed ? "32px 1fr" : `${libWidth}px 5px 1fr`,
      }}
    >
      {/* Left Block Library & Variables Drawer */}
      {libCollapsed ? (
        <div className="block-library panel-collapsed-rail">
          <button
            className="icon-btn"
            onClick={() => setLibCollapsed(false)}
            title="Expandir Biblioteca de Blocos"
          >
            <PanelLeftOpen size={14} />
          </button>
          <button
            className="collapsed-rail-label"
            onClick={() => setLibCollapsed(false)}
            title="Expandir Biblioteca de Blocos"
          >
            BLOCOS
          </button>
        </div>
      ) : (
        <>
          <div className="block-library">
            <div className="library-header">
              <span>BIBLIOTECA DE BLOCOS</span>
              <button
                className="icon-btn"
                onClick={() => setLibCollapsed(true)}
                title="Recolher Biblioteca de Blocos"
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
                placeholder="Filtrar blocos..."
              />
            </div>

            <div className="panel-scroll library-scroll">
              {groupedCatalog.map((group) => (
                <div key={group.category} className="lib-group">
                  <div className="lib-group-title">{CATEGORY_LABELS[group.category]}</div>
                  {group.items.map((blk) => (
                    <button
                      key={blk.type}
                      className="lib-block-btn"
                      onClick={() => handleAddBlock(blk)}
                      title={blk.description}
                    >
                      <Plus size={12} />
                      <div className="lib-block-text">
                        <span>{blk.title}</span>
                        <small className="mono">{blk.type}</small>
                      </div>
                    </button>
                  ))}
                </div>
              ))}

              <div className="lib-group">
                <div className="lib-group-title">
                  <Variable size={12} /> Variáveis ({workspace.project.variables.length})
                </div>
                <form onSubmit={handleCreateVarSubmit} className="quick-var-form">
                  <input
                    type="text"
                    value={newVarName}
                    onChange={(e) => setNewVarName(e.target.value)}
                    placeholder="nome_var"
                    pattern="^[A-Za-z_][A-Za-z0-9_]*$"
                    title="Identificador C++ válido (ex.: contador, estado_led)"
                  />
                  <div className="quick-var-row">
                    <select
                      value={newVarType}
                      onChange={(e) => setNewVarType(e.target.value as DataType)}
                    >
                      <option value="int">int</option>
                      <option value="float">float</option>
                      <option value="bool">bool</option>
                      <option value="string">string</option>
                    </select>
                    <input
                      type="text"
                      value={newVarInit}
                      onChange={(e) => setNewVarInit(e.target.value)}
                      placeholder="valor"
                    />
                    <button type="submit" className="btn-accent small-btn" title="Criar variável">
                      <Plus size={12} />
                    </button>
                  </div>
                </form>

                {workspace.project.variables.map((v) => (
                  <button
                    key={v.id}
                    className={`var-chip-btn ${
                      selection.kind === "variable" && selection.variableId === v.id ? "active" : ""
                    }`}
                    onClick={() => onSelect({ kind: "variable", variableId: v.id })}
                  >
                    <span className="mono">{v.name}</span>
                    <span className="muted mono">
                      {v.data_type} = {String(v.initial_value)}
                    </span>
                  </button>
                ))}
              </div>
            </div>
          </div>
          <ResizeHandle orientation="vertical" direction={1} onDelta={resizeLib} onReset={resetLib} />
        </>
      )}

      {/* Right React Flow Canvas */}
      <div className="block-canvas-col">
        <div className="graph-toolbar">
          <div className="graph-pills">
            {allGraphs.map((g) => (
              <button
                key={g.id}
                className={`graph-pill ${g.id === activeGraph.id ? "active" : ""}`}
                onClick={() => onSelectGraph(g.id)}
              >
                <span>{g.name}</span>
                <span className="mono muted">({g.nodes.length})</span>
              </button>
            ))}
            <button
              className="graph-pill add-pill"
              onClick={() => setShowNewGraph((v) => !v)}
              title="Criar novo evento, interrupção, timer ou função"
            >
              <Plus size={12} />
              <span>Novo</span>
            </button>
          </div>

          <div className="graph-toolbar-right">
            <div className="conn-legend">
              <span>
                <i style={{ background: "#f8fafc" }} /> Exec
              </span>
              <span>
                <i style={{ background: "#22c55e" }} /> GPIO
              </span>
              <span>
                <i style={{ background: "#38bdf8" }} /> Num
              </span>
              <span>
                <i style={{ background: "#f43f5e" }} /> Bool
              </span>
              <span>
                <i style={{ background: "#c084fc" }} /> Str
              </span>
            </div>

            {graphErrCount > 0 && (
              <span className="status-inline err">
                <XCircle size={13} /> {graphErrCount}
              </span>
            )}
            {graphWarnCount > 0 && (
              <span className="status-inline warn">
                <AlertTriangle size={13} /> {graphWarnCount}
              </span>
            )}

            {selection.kind === "block" && selection.graphId === activeGraph.id && (
              <button
                className="btn-ghost small-btn"
                onClick={handleDeleteSelected}
                title="Remover bloco selecionado"
              >
                <Trash2 size={13} />
              </button>
            )}
          </div>
        </div>

        {showNewGraph && (
          <form onSubmit={handleCreateGraphSubmit} className="new-graph-bar">
            <select
              value={newGraphKind}
              onChange={(e) =>
                setNewGraphKind(e.target.value as "event" | "interrupt" | "timer" | "function")
              }
            >
              <option value="function">Função</option>
              <option value="event">Evento</option>
              <option value="interrupt">Interrupção (ISR)</option>
              <option value="timer">Timer</option>
            </select>
            <input
              type="text"
              value={newGraphName}
              onChange={(e) => setNewGraphName(e.target.value)}
              placeholder="Nome (ex.: piscar_alerta, isr_botao)"
              required
            />
            <button type="submit" className="btn-accent small-btn">
              Criar área
            </button>
          </form>
        )}

        <div className="rf-container">
          <ReactFlow
            nodes={rfNodes}
            edges={rfEdges}
            nodeTypes={nodeTypes}
            onNodesChange={onNodesChange}
            onEdgesChange={onEdgesChange}
            onNodeDragStop={onNodeDragStop}
            onConnect={onConnect}
            isValidConnection={isValidConnection}
            onNodeClick={(_, node) =>
              onSelect({ kind: "block", graphId: activeGraph.id, nodeId: node.id })
            }
            onPaneClick={() => onSelect({ kind: "project" })}
            fitView
            deleteKeyCode={["Backspace", "Delete"]}
            proOptions={{ hideAttribution: true }}
          >
            <Background
              variant={BackgroundVariant.Dots}
              gap={18}
              size={1}
              color="#223044"
            />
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
