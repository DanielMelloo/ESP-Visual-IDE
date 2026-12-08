import React from "react";
import {
  Cpu,
  Download,
  FilePlus2,
  FolderOpen,
  Hammer,
  Package,
  PanelBottom,
  PanelLeft,
  PanelRight,
  Radio,
  Terminal,
  AlertTriangle,
  CheckCircle2,
  XCircle,
} from "lucide-react";
import type { WorkspaceSnapshot } from "../types/ide";

interface TopBarProps {
  workspace: WorkspaceSnapshot;
  building: boolean;
  leftCollapsed: boolean;
  rightCollapsed: boolean;
  bottomCollapsed: boolean;
  onToggleLeft: () => void;
  onToggleRight: () => void;
  onToggleBottom: () => void;
  onNewProject: () => void;
  onOpenProjectModal: () => void;
  onExportProject: () => void;
  onOpenPackages: () => void;
  onCompile: () => void;
  onToggleWifi: () => void;
  onToggleSerial: () => void;
  onSelectBoard: () => void;
}

export const TopBar: React.FC<TopBarProps> = ({
  workspace,
  building,
  leftCollapsed,
  rightCollapsed,
  bottomCollapsed,
  onToggleLeft,
  onToggleRight,
  onToggleBottom,
  onNewProject,
  onOpenProjectModal,
  onExportProject,
  onOpenPackages,
  onCompile,
  onToggleWifi,
  onToggleSerial,
  onSelectBoard,
}) => {
  const { project, board, validation, packages_count } = workspace;

  return (
    <header className="topbar">
      <div className="topbar-left">
        <div className="brand">
          <Cpu size={18} className="brand-icon" />
          <span className="brand-title">ESP Visual IDE</span>
          <span className="phase-pill">v1.0</span>
        </div>

        <div className="divider-v" />

        <div className="project-summary">
          <span className="project-name" title={project.metadata.description}>
            {project.metadata.name}
          </span>
          <button
            className="board-pill"
            onClick={onSelectBoard}
            title="Inspecionar placa atual"
          >
            {board ? `${board.manufacturer} ${board.model}` : project.board.board_id}
          </button>
        </div>
      </div>

      <div className="topbar-center">
        <button
          className={`toggle-chip ${project.features.wifi_enabled ? "active" : ""}`}
          onClick={onToggleWifi}
          title="Alternar uso de Wi-Fi (afeta validação de pinos ADC2)"
        >
          <Radio size={14} />
          <span>Wi-Fi: {project.features.wifi_enabled ? "ON" : "OFF"}</span>
        </button>

        <button
          className={`toggle-chip ${project.features.serial_console_enabled ? "active" : ""}`}
          onClick={onToggleSerial}
          title="Alternar Monitor Serial USB (afeta avisos em GPIO1/GPIO3)"
        >
          <Terminal size={14} />
          <span>UART0: {project.features.serial_console_enabled ? "ON" : "OFF"}</span>
        </button>

        <div
          className={`health-pill ${
            validation.error_count > 0
              ? "error"
              : validation.warning_count > 0
                ? "warning"
                : "ok"
          }`}
        >
          {validation.error_count > 0 ? (
            <>
              <XCircle size={14} />
              <span>
                {validation.error_count} erro(s) · {validation.warning_count} aviso(s)
              </span>
            </>
          ) : validation.warning_count > 0 ? (
            <>
              <AlertTriangle size={14} />
              <span>{validation.warning_count} aviso(s)</span>
            </>
          ) : (
            <>
              <CheckCircle2 size={14} />
              <span>Hardware válido</span>
            </>
          )}
        </div>
      </div>

      <div className="topbar-right">
        <div className="layout-toggles" title="Mostrar/recolher painéis">
          <button
            className={`icon-btn layout-toggle ${!leftCollapsed ? "active" : ""}`}
            onClick={onToggleLeft}
            title={leftCollapsed ? "Expandir Árvore do Projeto" : "Recolher Árvore do Projeto"}
          >
            <PanelLeft size={14} />
          </button>
          <button
            className={`icon-btn layout-toggle ${!bottomCollapsed ? "active" : ""}`}
            onClick={onToggleBottom}
            title={bottomCollapsed ? "Expandir Painel Inferior" : "Recolher Painel Inferior"}
          >
            <PanelBottom size={14} />
          </button>
          <button
            className={`icon-btn layout-toggle ${!rightCollapsed ? "active" : ""}`}
            onClick={onToggleRight}
            title={rightCollapsed ? "Expandir Inspector" : "Recolher Inspector"}
          >
            <PanelRight size={14} />
          </button>
        </div>

        <div className="divider-v" />

        <button className="btn-ghost" onClick={onNewProject} title="Criar novo projeto">
          <FilePlus2 size={15} />
          <span>Novo</span>
        </button>

        <button
          className="btn-ghost"
          onClick={onOpenProjectModal}
          title="Abrir projeto ESP existente (PlatformIO / Arduino .ino / .espide.json) ou gerar pasta"
        >
          <FolderOpen size={15} />
          <span>Abrir / Gerar ESP</span>
        </button>

        <button className="btn-ghost" onClick={onExportProject} title="Exportar .espide.json">
          <Download size={15} />
          <span>Exportar</span>
        </button>

        <button className="btn-ghost" onClick={onOpenPackages} title="Gerenciar pacotes de hardware">
          <Package size={15} />
          <span>Pacotes ({packages_count})</span>
        </button>

        <button
          className="btn-accent"
          onClick={onCompile}
          disabled={building}
          title="Gerar C++ e compilar via PlatformIO"
        >
          <Hammer size={15} />
          <span>{building ? "Compilando..." : "Compilar"}</span>
        </button>
      </div>
    </header>
  );
};
