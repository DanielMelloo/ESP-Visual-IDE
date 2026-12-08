import React, { useCallback, useEffect, useState } from "react";
import { ideApi } from "./api/client";
import { BoardPinoutView } from "./components/BoardPinoutView";
import { BottomPanel } from "./components/BottomPanel";
import { InspectorPanel } from "./components/InspectorPanel";
import { NewProjectModal, PackageManagerModal } from "./components/Modals";
import { ProjectTree } from "./components/ProjectTree";
import { TopBar } from "./components/TopBar";
import type {
  BlockDefinition,
  BlockNode,
  CenterTab,
  DataType,
  GpioConfig,
  GraphContainer,
  GraphEdge,
  SelectionTarget,
  WorkspaceSnapshot,
} from "./types/ide";

function nowTime(): string {
  return new Date().toLocaleTimeString("pt-BR", { hour12: false });
}

function findGraph(workspace: WorkspaceSnapshot, graphId: string): GraphContainer | undefined {
  const g = workspace.project.graphs;
  return [g.setup, g.loop, ...g.events, ...g.interrupts, ...g.timers, ...g.functions].find(
    (item) => item.id === graphId
  );
}

export const App: React.FC = () => {
  const [workspace, setWorkspace] = useState<WorkspaceSnapshot | null>(null);
  const [catalog, setCatalog] = useState<BlockDefinition[]>([]);
  const [activeTab, setActiveTab] = useState<CenterTab>("blocks");
  const [activeGraphId, setActiveGraphId] = useState<string>("loop");
  const [selection, setSelection] = useState<SelectionTarget>({ kind: "gpio", gpio: 2 });
  const [loadingError, setLoadingError] = useState<string | null>(null);
  const [newModalOpen, setNewModalOpen] = useState(false);
  const [pkgModalOpen, setPkgModalOpen] = useState(false);
  const [messages, setMessages] = useState<Array<{ id: number; time: string; text: string }>>([]);

  const logMessage = useCallback((text: string) => {
    setMessages((prev) => [{ id: Date.now() + Math.random(), time: nowTime(), text }, ...prev]);
  }, []);

  const refreshWorkspace = useCallback(async () => {
    try {
      const [snap, blocks] = await Promise.all([
        ideApi.getWorkspace(),
        ideApi.getBlockCatalog(),
      ]);
      setWorkspace(snap);
      setCatalog(blocks);
      setLoadingError(null);
    } catch (err) {
      setLoadingError(err instanceof Error ? err.message : String(err));
    }
  }, []);

  useEffect(() => {
    void refreshWorkspace().then(() => {
      logMessage("ESP Visual IDE (Fase 2) iniciado. Editor de blocos e pacote ESP32 carregados.");
    });
  }, [refreshWorkspace, logMessage]);

  const handleUpdateGpio = async (gpio: number, patch: Partial<GpioConfig>) => {
    const snap = await ideApi.updateGpio(gpio, patch);
    setWorkspace(snap);
    logMessage(`GPIO${gpio} atualizado (${patch.mode ?? snap.project.gpios[String(gpio)]?.mode ?? "ok"}).`);
  };

  const handleUpdateProject = async (patch: {
    name?: string;
    description?: string;
    author?: string;
    features?: WorkspaceSnapshot["project"]["features"];
  }) => {
    const snap = await ideApi.updateProjectMetadata(patch);
    setWorkspace(snap);
    logMessage("Propriedades do projeto atualizadas e validadas.");
  };

  const handleSaveGraph = async (
    graphId: string,
    nodes: BlockNode[],
    edges: GraphEdge[]
  ) => {
    const snap = await ideApi.updateGraph(graphId, { nodes, edges });
    setWorkspace(snap);
  };

  const handleCreateGraph = async (
    name: string,
    kind: "event" | "interrupt" | "timer" | "function"
  ) => {
    const snap = await ideApi.createGraph({ name, kind });
    setWorkspace(snap);
    const list =
      kind === "event"
        ? snap.project.graphs.events
        : kind === "interrupt"
          ? snap.project.graphs.interrupts
          : kind === "timer"
            ? snap.project.graphs.timers
            : snap.project.graphs.functions;
    const created = list[list.length - 1];
    if (created) {
      setActiveGraphId(created.id);
      setActiveTab("blocks");
      logMessage(`Área '${created.name}' (${kind}) criada.`);
    }
  };

  const handleUpdateBlock = async (
    graphId: string,
    nodeId: string,
    patch: Partial<BlockNode>
  ) => {
    if (!workspace) return;
    const graph = findGraph(workspace, graphId);
    if (!graph) return;
    const nextNodes = graph.nodes.map((n) => (n.id === nodeId ? { ...n, ...patch } : n));
    await handleSaveGraph(graphId, nextNodes, graph.edges);
  };

  const handleDeleteBlock = async (graphId: string, nodeId: string) => {
    if (!workspace) return;
    const graph = findGraph(workspace, graphId);
    if (!graph) return;
    const nextNodes = graph.nodes.filter((n) => n.id !== nodeId);
    const nextEdges = graph.edges.filter(
      (e) => e.source_node !== nodeId && e.target_node !== nodeId
    );
    await handleSaveGraph(graphId, nextNodes, nextEdges);
    setSelection({ kind: "project" });
    logMessage(`Bloco '${nodeId}' removido de '${graph.name}'.`);
  };

  const handleCreateVariable = async (payload: {
    name: string;
    data_type: DataType;
    initial_value: unknown;
    is_const?: boolean;
  }) => {
    const snap = await ideApi.createVariable(payload);
    setWorkspace(snap);
    const created = snap.project.variables.find((v) => v.name === payload.name);
    if (created) {
      setSelection({ kind: "variable", variableId: created.id });
    }
    logMessage(`Variável '${payload.name}' (${payload.data_type}) criada.`);
  };

  const handleUpdateVariable = async (
    variableId: string,
    patch: {
      name?: string;
      data_type?: DataType;
      initial_value?: unknown;
      is_const?: boolean;
      notes?: string;
    }
  ) => {
    const snap = await ideApi.updateVariable(variableId, patch);
    setWorkspace(snap);
  };

  const handleDeleteVariable = async (variableId: string) => {
    const snap = await ideApi.deleteVariable(variableId);
    setWorkspace(snap);
    setSelection({ kind: "project" });
    logMessage("Variável removida e referências revalidadas.");
  };

  const handleCreateProject = async (payload: {
    name: string;
    description: string;
    board_id: string;
    framework: string;
  }) => {
    const snap = await ideApi.newProject(payload);
    setWorkspace(snap);
    setActiveGraphId("setup");
    setSelection({ kind: "board" });
    logMessage(`Novo projeto '${snap.project.metadata.name}' criado para ${payload.board_id}.`);
  };

  const handleOpenProjectFile = async (file: File) => {
    try {
      const text = await file.text();
      const parsed = JSON.parse(text);
      const snap = await ideApi.openProjectJson(parsed);
      setWorkspace(snap);
      setActiveGraphId("setup");
      setSelection({ kind: "project" });
      logMessage(`Projeto '${file.name}' carregado com sucesso.`);
    } catch (err) {
      logMessage(`Erro ao abrir projeto: ${err instanceof Error ? err.message : String(err)}`);
    }
  };

  const handleExportProject = async () => {
    const data = await ideApi.exportProjectJson();
    const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    const slug = (workspace?.project.metadata.name ?? "projeto")
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, "-")
      .replace(/(^-|-$)/g, "");
    a.href = url;
    a.download = `${slug || "projeto"}.espide.json`;
    a.click();
    URL.revokeObjectURL(url);
    logMessage(`Projeto exportado como '${a.download}'.`);
  };

  const handleFocusBlock = useCallback((graphId: string, nodeId?: string) => {
    setActiveGraphId(graphId);
    setActiveTab("blocks");
    if (nodeId) {
      setSelection({ kind: "block", graphId, nodeId });
    }
  }, []);

  if (loadingError) {
    return (
      <div className="fatal-screen">
        <h2>Não foi possível conectar ao backend do ESP Visual IDE</h2>
        <p>{loadingError}</p>
        <button className="btn-accent" onClick={() => void refreshWorkspace()}>
          Tentar novamente
        </button>
      </div>
    );
  }

  if (!workspace) {
    return (
      <div className="fatal-screen">
        <p>Carregando workspace e pacotes de hardware...</p>
      </div>
    );
  }

  return (
    <div className="ide-shell">
      <TopBar
        workspace={workspace}
        onNewProject={() => setNewModalOpen(true)}
        onOpenProjectFile={(f) => void handleOpenProjectFile(f)}
        onExportProject={() => void handleExportProject()}
        onOpenPackages={() => setPkgModalOpen(true)}
        onToggleWifi={() =>
          void handleUpdateProject({
            features: {
              ...workspace.project.features,
              wifi_enabled: !workspace.project.features.wifi_enabled,
            },
          })
        }
        onToggleSerial={() =>
          void handleUpdateProject({
            features: {
              ...workspace.project.features,
              serial_console_enabled: !workspace.project.features.serial_console_enabled,
            },
          })
        }
        onSelectBoard={() => {
          setSelection({ kind: "board" });
          setActiveTab("pinout");
        }}
      />

      <div className="ide-middle">
        <ProjectTree
          tree={workspace.tree}
          selection={selection}
          activeGraphId={activeGraphId}
          onSelect={(target) => {
            setSelection(target);
            if (target.kind === "board" || target.kind === "gpio") {
              if (activeTab !== "pinout" && activeTab !== "matrix") {
                setActiveTab("pinout");
              }
            }
          }}
          onOpenGraph={(graphId) => {
            setActiveGraphId(graphId);
            setActiveTab("blocks");
          }}
          onNotifySection={logMessage}
        />

        <BoardPinoutView
          workspace={workspace}
          catalog={catalog}
          activeTab={activeTab}
          activeGraphId={activeGraphId}
          selection={selection}
          onChangeTab={setActiveTab}
          onSelectGraph={setActiveGraphId}
          onSelect={setSelection}
          onSaveGraph={handleSaveGraph}
          onCreateGraph={handleCreateGraph}
          onCreateVariable={handleCreateVariable}
          onLog={logMessage}
        />

        <InspectorPanel
          workspace={workspace}
          catalog={catalog}
          selection={selection}
          onUpdateGpio={handleUpdateGpio}
          onUpdateProject={handleUpdateProject}
          onUpdateBlock={handleUpdateBlock}
          onDeleteBlock={handleDeleteBlock}
          onUpdateVariable={handleUpdateVariable}
          onDeleteVariable={handleDeleteVariable}
          onFocusBlock={handleFocusBlock}
        />
      </div>

      <BottomPanel
        validation={workspace.validation}
        messages={messages}
        onSelect={setSelection}
        onFocusBlock={handleFocusBlock}
      />

      <NewProjectModal
        open={newModalOpen}
        onClose={() => setNewModalOpen(false)}
        onCreate={handleCreateProject}
      />

      <PackageManagerModal
        open={pkgModalOpen}
        onClose={() => setPkgModalOpen(false)}
        onPackagesChanged={async () => {
          await refreshWorkspace();
          logMessage("Lista de pacotes atualizada.");
        }}
      />
    </div>
  );
};
