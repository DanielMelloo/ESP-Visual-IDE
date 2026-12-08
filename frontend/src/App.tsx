import React, { useCallback, useEffect, useState } from "react";
import { ideApi } from "./api/client";
import { BoardPinoutView } from "./components/BoardPinoutView";
import { BottomPanel } from "./components/BottomPanel";
import { InspectorPanel } from "./components/InspectorPanel";
import { NewProjectModal, PackageManagerModal } from "./components/Modals";
import { ProjectTree } from "./components/ProjectTree";
import { TopBar } from "./components/TopBar";
import type { GpioConfig, SelectionTarget, WorkspaceSnapshot } from "./types/ide";

function nowTime(): string {
  return new Date().toLocaleTimeString("pt-BR", { hour12: false });
}

export const App: React.FC = () => {
  const [workspace, setWorkspace] = useState<WorkspaceSnapshot | null>(null);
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
      const snap = await ideApi.getWorkspace();
      setWorkspace(snap);
      setLoadingError(null);
    } catch (err) {
      setLoadingError(err instanceof Error ? err.message : String(err));
    }
  }, []);

  useEffect(() => {
    void refreshWorkspace().then(() => {
      logMessage("ESP Visual IDE (Fase 1) iniciado. Pacote ESP32 DevKit V1 carregado.");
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

  const handleCreateProject = async (payload: {
    name: string;
    description: string;
    board_id: string;
    framework: string;
  }) => {
    const snap = await ideApi.newProject(payload);
    setWorkspace(snap);
    setSelection({ kind: "board" });
    logMessage(`Novo projeto '${snap.project.metadata.name}' criado para ${payload.board_id}.`);
  };

  const handleOpenProjectFile = async (file: File) => {
    try {
      const text = await file.text();
      const parsed = JSON.parse(text);
      const snap = await ideApi.openProjectJson(parsed);
      setWorkspace(snap);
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
        onSelectBoard={() => setSelection({ kind: "board" })}
      />

      <div className="ide-middle">
        <ProjectTree
          tree={workspace.tree}
          selection={selection}
          onSelect={setSelection}
          onNotifySection={logMessage}
        />

        <BoardPinoutView
          workspace={workspace}
          selection={selection}
          onSelect={setSelection}
        />

        <InspectorPanel
          workspace={workspace}
          selection={selection}
          onUpdateGpio={handleUpdateGpio}
          onUpdateProject={handleUpdateProject}
        />
      </div>

      <BottomPanel
        validation={workspace.validation}
        messages={messages}
        onSelect={setSelection}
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
