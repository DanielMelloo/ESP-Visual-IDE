import React, { useCallback, useEffect, useState } from "react";
import { ideApi } from "./api/client";
import { BoardPinoutView } from "./components/BoardPinoutView";
import { BottomPanel, type BottomTab } from "./components/BottomPanel";
import { InspectorPanel } from "./components/InspectorPanel";
import {
  NewProjectModal,
  OpenEspProjectModal,
  PackageManagerModal,
} from "./components/Modals";
import { ProjectTree } from "./components/ProjectTree";
import { ResizeHandle } from "./components/ResizeHandle";
import { TopBar } from "./components/TopBar";
import { usePersistedBool, usePersistedNumber } from "./hooks/usePanelLayout";
import type {
  BlockDefinition,
  BlockNode,
  BuildEnvironmentResponse,
  BuildJobStatus,
  CenterTab,
  ComponentDefinition,
  DataType,
  GpioConfig,
  GraphContainer,
  GraphEdge,
  SchematicNode,
  SchematicWire,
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
  const [componentsCatalog, setComponentsCatalog] = useState<ComponentDefinition[]>([]);
  const [activeTab, setActiveTab] = useState<CenterTab>("schematic");
  const [activeGraphId, setActiveGraphId] = useState<string>("loop");
  const [bottomTab, setBottomTab] = useState<BottomTab>("diagnostics");
  const [selection, setSelection] = useState<SelectionTarget>({ kind: "gpio", gpio: 4 });
  const [loadingError, setLoadingError] = useState<string | null>(null);
  const [newModalOpen, setNewModalOpen] = useState(false);
  const [openEspModalOpen, setOpenEspModalOpen] = useState(false);
  const [pkgModalOpen, setPkgModalOpen] = useState(false);
  const [buildEnv, setBuildEnv] = useState<BuildEnvironmentResponse | null>(null);
  const [buildJob, setBuildJob] = useState<BuildJobStatus | null>(null);
  const [selectedPort, setSelectedPort] = useState("");
  const [messages, setMessages] = useState<Array<{ id: number; time: string; text: string }>>([]);
  const building = buildJob?.status === "running";

  // Resizable & collapsible panel layout (persisted in localStorage)
  const [leftWidth, resizeLeft, resetLeft] = usePersistedNumber("espide.leftWidth", 280, 180, 520);
  const [rightWidth, resizeRight, resetRight] = usePersistedNumber("espide.rightWidth", 340, 240, 600);
  const [bottomHeight, resizeBottom, resetBottom] = usePersistedNumber("espide.bottomHeight", 200, 110, 520);
  const [leftCollapsed, setLeftCollapsed] = usePersistedBool("espide.leftCollapsed", false);
  const [rightCollapsed, setRightCollapsed] = usePersistedBool("espide.rightCollapsed", false);
  const [bottomCollapsed, setBottomCollapsed] = usePersistedBool("espide.bottomCollapsed", false);

  const logMessage = useCallback((text: string) => {
    setMessages((prev) => [{ id: Date.now() + Math.random(), time: nowTime(), text }, ...prev]);
  }, []);

  const refreshBuildEnv = useCallback(async () => {
    try {
      const env = await ideApi.getBuildStatus();
      setBuildEnv(env);
    } catch {
      // ignore if backend unavailable
    }
  }, []);

  const refreshWorkspace = useCallback(async () => {
    try {
      const [snap, blocks, comps] = await Promise.all([
        ideApi.getWorkspace(),
        ideApi.getBlockCatalog(),
        ideApi.listComponents(),
      ]);
      setWorkspace(snap);
      setCatalog(blocks);
      setComponentsCatalog(comps);
      setLoadingError(null);
    } catch (err) {
      setLoadingError(err instanceof Error ? err.message : String(err));
    }
  }, []);

  useEffect(() => {
    void refreshWorkspace().then(() => {
      logMessage(
        "ESP Visual IDE (Fase 4) iniciado. Catálogo de componentes e Esquema Elétrico Integrado prontos."
      );
    });
    void refreshBuildEnv();
  }, [refreshWorkspace, refreshBuildEnv, logMessage]);

  // Poll streaming build progress while a PlatformIO job is running
  useEffect(() => {
    if (buildJob?.status !== "running") return;
    let alive = true;
    const timer = window.setInterval(async () => {
      try {
        const next = await ideApi.getBuildJob();
        if (!alive) return;
        setBuildJob(next);
        if (next.status !== "running") {
          logMessage(
            next.status === "success"
              ? `${next.stage} (${(next.elapsed_ms / 1000).toFixed(1)}s).`
              : `${next.stage}${next.error_summary ? ` — ${next.error_summary}` : ""}`
          );
        }
      } catch (err) {
        if (!alive) return;
        const msg = err instanceof Error ? err.message : String(err);
        setBuildJob((prev) =>
          prev
            ? {
                ...prev,
                status: "failed",
                stage: "Erro de comunicação com o backend",
                error_summary: msg,
              }
            : null
        );
      }
    }, 350);
    return () => {
      alive = false;
      window.clearInterval(timer);
    };
  }, [buildJob?.status, logMessage]);

  const handleCompile = useCallback(async () => {
    setBottomTab("build");
    setBottomCollapsed(false);
    logMessage("Gerando IR/AST → C++ e iniciando compilação PlatformIO...");
    try {
      const job = await ideApi.startBuildJob({ action: "compile", force: false });
      setBuildJob(job);
      if (job.status !== "running") {
        logMessage(job.error_summary || job.stage);
      }
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err);
      setBuildJob({
        job_id: Date.now(),
        status: "failed",
        action: "compile",
        stage: "Falha ao iniciar compilação",
        progress_pct: 0,
        exit_code: -1,
        command: [],
        build_dir: "",
        elapsed_ms: 0,
        error_summary: msg,
        memory_summary: [],
        lines: [`[ERRO] ${msg}`],
        diagnostics: [],
      });
      logMessage(`Erro ao compilar: ${msg}`);
    }
  }, [logMessage, setBottomCollapsed]);

  const handleUpload = useCallback(async () => {
    setBottomTab("build");
    setBottomCollapsed(false);
    logMessage(
      `Iniciando upload de firmware${selectedPort ? ` em ${selectedPort}` : " (porta automática)"}...`
    );
    try {
      const job = await ideApi.startBuildJob({
        action: "upload",
        port: selectedPort || undefined,
        force: false,
      });
      setBuildJob(job);
      if (job.status !== "running") {
        logMessage(job.error_summary || job.stage);
      }
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err);
      setBuildJob({
        job_id: Date.now(),
        status: "failed",
        action: "upload",
        stage: "Falha ao iniciar upload",
        progress_pct: 0,
        exit_code: -1,
        command: [],
        build_dir: "",
        elapsed_ms: 0,
        error_summary: msg,
        memory_summary: [],
        lines: [`[ERRO] ${msg}`],
        diagnostics: [],
      });
      logMessage(`Erro no upload: ${msg}`);
    }
  }, [selectedPort, logMessage, setBottomCollapsed]);

  const handleCancelBuild = useCallback(async () => {
    try {
      const job = await ideApi.cancelBuildJob();
      setBuildJob(job);
      logMessage("Compilação/upload cancelado pelo usuário.");
    } catch {
      // ignore
    }
  }, [logMessage]);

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

  const handleAddComponent = async (componentId: string) => {
    const snap = await ideApi.addComponent({
      component_id: componentId,
      add_to_schematic: true,
    });
    setWorkspace(snap);
    const added = snap.project.components[snap.project.components.length - 1];
    if (added) {
      setSelection({ kind: "component", instanceId: added.id });
      logMessage(`Componente '${added.name}' adicionado ao projeto e ao esquema elétrico.`);
    }
  };

  const handleUpdateComponent = async (
    instanceId: string,
    patch: { name?: string; gpio_bindings?: Record<string, number>; notes?: string }
  ) => {
    const snap = await ideApi.updateComponent(instanceId, patch);
    setWorkspace(snap);
  };

  const handleDeleteComponent = async (instanceId: string) => {
    const snap = await ideApi.deleteComponent(instanceId);
    setWorkspace(snap);
    setSelection({ kind: "project" });
    logMessage("Componente removido do projeto e do esquema elétrico.");
  };

  const handleSaveSchematic = async (nodes: SchematicNode[], wires: SchematicWire[]) => {
    const snap = await ideApi.updateSchematic({ nodes, wires });
    setWorkspace(snap);
  };

  const handleUpdateWire = async (
    wireId: string,
    patch: { physical_verified?: boolean; net_label?: string; wire_kind?: string; notes?: string }
  ) => {
    const snap = await ideApi.updateWire(wireId, patch);
    setWorkspace(snap);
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

  const handleOpenSchematic = useCallback((componentInstanceId?: string) => {
    setActiveTab("schematic");
    if (componentInstanceId) {
      setSelection({ kind: "component", instanceId: componentInstanceId });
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

  const middleGridCols = [
    leftCollapsed ? "32px" : `${leftWidth}px 5px`,
    "1fr",
    rightCollapsed ? "32px" : `5px ${rightWidth}px`,
  ].join(" ");

  const shellGridRows = bottomCollapsed
    ? "46px 1fr 37px"
    : `46px 1fr 5px ${bottomHeight}px`;

  return (
    <div className="ide-shell" style={{ gridTemplateRows: shellGridRows }}>
      <TopBar
        workspace={workspace}
        building={building}
        leftCollapsed={leftCollapsed}
        rightCollapsed={rightCollapsed}
        bottomCollapsed={bottomCollapsed}
        onToggleLeft={() => setLeftCollapsed((v) => !v)}
        onToggleRight={() => setRightCollapsed((v) => !v)}
        onToggleBottom={() => setBottomCollapsed((v) => !v)}
        onNewProject={() => setNewModalOpen(true)}
        onOpenProjectModal={() => setOpenEspModalOpen(true)}
        onExportProject={() => void handleExportProject()}
        onOpenPackages={() => setPkgModalOpen(true)}
        onCompile={() => void handleCompile()}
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

      <div className="ide-middle" style={{ gridTemplateColumns: middleGridCols }}>
        <ProjectTree
          tree={workspace.tree}
          selection={selection}
          activeGraphId={activeGraphId}
          collapsed={leftCollapsed}
          onToggleCollapse={() => setLeftCollapsed((v) => !v)}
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
          onOpenSchematic={handleOpenSchematic}
          onNotifySection={logMessage}
        />

        {!leftCollapsed && (
          <ResizeHandle
            orientation="vertical"
            direction={1}
            onDelta={resizeLeft}
            onReset={resetLeft}
          />
        )}

        <BoardPinoutView
          workspace={workspace}
          catalog={catalog}
          componentsCatalog={componentsCatalog}
          activeTab={activeTab}
          activeGraphId={activeGraphId}
          selection={selection}
          building={building}
          onChangeTab={setActiveTab}
          onSelectGraph={setActiveGraphId}
          onSelect={setSelection}
          onSaveGraph={handleSaveGraph}
          onCreateGraph={handleCreateGraph}
          onCreateVariable={handleCreateVariable}
          onAddComponent={handleAddComponent}
          onSaveSchematic={handleSaveSchematic}
          onToggleWireVerified={(wireId, verified) =>
            handleUpdateWire(wireId, { physical_verified: verified })
          }
          onCompile={handleCompile}
          onUpload={handleUpload}
          onFocusBlock={handleFocusBlock}
          onLog={logMessage}
        />

        {!rightCollapsed && (
          <ResizeHandle
            orientation="vertical"
            direction={-1}
            onDelta={resizeRight}
            onReset={resetRight}
          />
        )}

        <InspectorPanel
          workspace={workspace}
          catalog={catalog}
          componentsCatalog={componentsCatalog}
          selection={selection}
          collapsed={rightCollapsed}
          onToggleCollapse={() => setRightCollapsed((v) => !v)}
          onUpdateGpio={handleUpdateGpio}
          onUpdateProject={handleUpdateProject}
          onUpdateBlock={handleUpdateBlock}
          onDeleteBlock={handleDeleteBlock}
          onUpdateVariable={handleUpdateVariable}
          onDeleteVariable={handleDeleteVariable}
          onUpdateComponent={handleUpdateComponent}
          onDeleteComponent={handleDeleteComponent}
          onUpdateWire={handleUpdateWire}
          onFocusBlock={handleFocusBlock}
          onOpenSchematic={handleOpenSchematic}
        />
      </div>

      {!bottomCollapsed && (
        <ResizeHandle
          orientation="horizontal"
          direction={-1}
          onDelta={resizeBottom}
          onReset={resetBottom}
        />
      )}

      <BottomPanel
        validation={workspace.validation}
        messages={messages}
        activeTab={bottomTab}
        collapsed={bottomCollapsed}
        onToggleCollapse={() => setBottomCollapsed((v) => !v)}
        onChangeTab={setBottomTab}
        buildEnv={buildEnv}
        buildJob={buildJob}
        building={building}
        selectedPort={selectedPort}
        onSelectPort={setSelectedPort}
        onRefreshBuildEnv={refreshBuildEnv}
        onCompile={handleCompile}
        onUpload={handleUpload}
        onCancelBuild={handleCancelBuild}
        onSelect={setSelection}
        onFocusBlock={handleFocusBlock}
        onOpenSchematic={handleOpenSchematic}
      />

      <NewProjectModal
        open={newModalOpen}
        onClose={() => setNewModalOpen(false)}
        onCreate={handleCreateProject}
      />

      <OpenEspProjectModal
        open={openEspModalOpen}
        onClose={() => setOpenEspModalOpen(false)}
        onImported={(snap, rep) => {
          setWorkspace(snap);
          setActiveGraphId("setup");
          setActiveTab("blocks");
          setSelection({ kind: "board" });
          logMessage(
            `Projeto ESP '${rep.project_name}' aberto (${rep.source_format}) — placa ${rep.detected_board_id}, ${rep.detected_pins.length} GPIO(s).`
          );
        }}
        onExportedFolder={(info) => {
          logMessage(
            `Projeto PlatformIO gerado em '${info.exported_dir}' (${info.files.join(", ")}).`
          );
        }}
      />

      <PackageManagerModal
        open={pkgModalOpen}
        onClose={() => setPkgModalOpen(false)}
        onPackagesChanged={async () => {
          await refreshWorkspace();
          logMessage("Lista de pacotes e catálogo de componentes atualizados.");
        }}
      />
    </div>
  );
};
