import React, { useRef } from "react";
import {
  Cpu,
  Download,
  FilePlus2,
  FolderOpen,
  Hammer,
  Package,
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
  onNewProject: () => void;
  onOpenProjectFile: (file: File) => void;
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
  onNewProject,
  onOpenProjectFile,
  onExportProject,
  onOpenPackages,
  onCompile,
  onToggleWifi,
  onToggleSerial,
  onSelectBoard,
}) => {
  const fileInputRef = useRef<HTMLInputElement>(null);
  const { project, board, validation, packages_count } = workspace;

  return (
    <header className="topbar">
      <div className="topbar-left">
        <div className="brand">
          <Cpu size={18} className="brand-icon" />
          <span className="brand-title">ESP Visual IDE</span>
          <span className="phase-pill">Fase 3</span>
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
        <button className="btn-ghost" onClick={onNewProject} title="Criar novo projeto">
          <FilePlus2 size={15} />
          <span>Novo</span>
        </button>

        <button
          className="btn-ghost"
          onClick={() => fileInputRef.current?.click()}
          title="Abrir arquivo .espide.json"
        >
          <FolderOpen size={15} />
          <span>Abrir</span>
        </button>
        <input
          ref={fileInputRef}
          type="file"
          accept=".json,.espide.json"
          style={{ display: "none" }}
          onChange={(e) => {
            const file = e.target.files?.[0];
            if (file) onOpenProjectFile(file);
            e.target.value = "";
          }}
        />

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
