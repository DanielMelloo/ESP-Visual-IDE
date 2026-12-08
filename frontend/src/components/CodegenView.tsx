import React, { useCallback, useEffect, useState } from "react";
import {
  AlertTriangle,
  Check,
  Code2,
  Copy,
  Download,
  FileCode2,
  Hammer,
  PanelLeftClose,
  PanelLeftOpen,
  RefreshCw,
  Upload,
} from "lucide-react";
import { ideApi } from "../api/client";
import { usePersistedBool, usePersistedNumber } from "../hooks/usePanelLayout";
import type { CodegenPreviewResponse, WorkspaceSnapshot } from "../types/ide";
import { ResizeHandle } from "./ResizeHandle";

interface CodegenViewProps {
  workspace: WorkspaceSnapshot;
  building: boolean;
  onCompile: () => Promise<void>;
  onUpload: () => Promise<void>;
  onFocusBlock: (graphId: string, nodeId?: string) => void;
  onLog: (msg: string) => void;
}

export const CodegenView: React.FC<CodegenViewProps> = ({
  workspace,
  building,
  onCompile,
  onUpload,
  onFocusBlock,
  onLog,
}) => {
  const [preview, setPreview] = useState<CodegenPreviewResponse | null>(null);
  const [selectedFile, setSelectedFile] = useState<string>("src/main.cpp");
  const [copied, setCopied] = useState(false);
  const [loading, setLoading] = useState(false);
  const [sidebarWidth, resizeSidebar, resetSidebar] = usePersistedNumber(
    "espide.codegenSidebarWidth",
    220,
    160,
    400
  );
  const [sidebarCollapsed, setSidebarCollapsed] = usePersistedBool(
    "espide.codegenSidebarCollapsed",
    false
  );

  const loadCodegen = useCallback(async () => {
    setLoading(true);
    try {
      const res = await ideApi.generateCode();
      setPreview(res);
    } catch (err) {
      onLog(`Erro ao gerar C++: ${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setLoading(false);
    }
  }, [onLog]);

  // Regenerate automatically whenever the structured project changes
  useEffect(() => {
    void loadCodegen();
  }, [
    loadCodegen,
    workspace.project.metadata.updated_at,
    workspace.project.graphs,
    workspace.project.variables,
    workspace.project.gpios,
  ]);

  const activeFile = preview?.codegen.files.find((f) => f.path === selectedFile);
  const displayedText =
    selectedFile === "__ir__"
      ? JSON.stringify(preview?.ir ?? {}, null, 2)
      : activeFile?.content ?? "";
  const sourceMap = selectedFile === "__ir__" ? {} : activeFile?.source_block_map ?? {};

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(displayedText);
      setCopied(true);
      setTimeout(() => setCopied(false), 1600);
    } catch {
      onLog("Não foi possível copiar para a área de transferência.");
    }
  };

  const handleExportZip = () => {
    const link = document.createElement("a");
    link.href = "/api/codegen/export-zip";
    link.download = "esp32-platformio.zip";
    link.click();
    onLog("Exportando projeto PlatformIO (.zip)...");
  };

  return (
    <div
      className="codegen-layout"
      style={{
        gridTemplateColumns: sidebarCollapsed ? "32px 1fr" : `${sidebarWidth}px 5px 1fr`,
      }}
    >
      {sidebarCollapsed ? (
        <div className="codegen-sidebar panel-collapsed-rail">
          <button
            className="icon-btn"
            onClick={() => setSidebarCollapsed(false)}
            title="Expandir Arquivos Gerados"
          >
            <PanelLeftOpen size={14} />
          </button>
          <button
            className="collapsed-rail-label"
            onClick={() => setSidebarCollapsed(false)}
            title="Expandir Arquivos Gerados"
          >
            ARQUIVOS
          </button>
        </div>
      ) : (
        <>
          <div className="codegen-sidebar">
            <div className="library-header">
              <span>ARQUIVOS GERADOS</span>
              <button
                className="icon-btn"
                onClick={() => setSidebarCollapsed(true)}
                title="Recolher Arquivos Gerados"
              >
                <PanelLeftClose size={13} />
              </button>
            </div>
            <div className="codegen-file-list">
              {(preview?.codegen.files ?? []).map((f) => (
                <button
                  key={f.path}
                  className={`codegen-file-btn ${selectedFile === f.path ? "active" : ""}`}
                  onClick={() => setSelectedFile(f.path)}
                >
                  <FileCode2 size={14} />
                  <span className="mono">{f.path}</span>
                </button>
              ))}
              <div className="codegen-sep" />
              <button
                className={`codegen-file-btn ${selectedFile === "__ir__" ? "active" : ""}`}
                onClick={() => setSelectedFile("__ir__")}
              >
                <Code2 size={14} />
                <span className="mono">IR / AST (JSON)</span>
              </button>
            </div>

            <div className="codegen-meta-box">
              <div className="card-title">Pipeline de Geração</div>
              <div className="pipeline-steps mono">
                <span>Modelo (.espide.json)</span>
                <span>↓ IR/AST</span>
                <span>↓ Validação</span>
                <span>↓ C++ (Arduino)</span>
                <span>↓ PlatformIO Build</span>
              </div>
              <p className="card-note">
                Trechos dentro de <code>USER_CODE_BEGIN/END</code> são preservados ao regenerar.
              </p>
            </div>
          </div>
          <ResizeHandle
            orientation="vertical"
            direction={1}
            onDelta={resizeSidebar}
            onReset={resetSidebar}
          />
        </>
      )}

      <div className="codegen-main">
        <div className="codegen-toolbar">
          <div className="codegen-toolbar-left">
            <span className="mono strong">
              {selectedFile === "__ir__" ? "Representação Intermediária (ProgramIR)" : selectedFile}
            </span>
            {preview && !preview.valid && (
              <span className="status-inline err">
                <AlertTriangle size={13} />
                {preview.validation.error_count} erro(s) de validação bloqueiam a compilação
              </span>
            )}
          </div>
          <div className="codegen-toolbar-right">
            <button
              className="btn-ghost small-btn"
              onClick={() => void loadCodegen()}
              disabled={loading}
            >
              <RefreshCw size={13} />
              <span>Regenerar</span>
            </button>
            <button className="btn-ghost small-btn" onClick={() => void handleCopy()}>
              {copied ? <Check size={13} /> : <Copy size={13} />}
              <span>{copied ? "Copiado" : "Copiar"}</span>
            </button>
            <button className="btn-ghost small-btn" onClick={handleExportZip}>
              <Download size={13} />
              <span>Exportar .ZIP</span>
            </button>
            <button
              className="btn-accent small-btn"
              onClick={() => void onCompile()}
              disabled={building}
            >
              <Hammer size={13} />
              <span>{building ? "Compilando..." : "Compilar"}</span>
            </button>
            <button
              className="btn-ghost small-btn"
              onClick={() => void onUpload()}
              disabled={building}
            >
              <Upload size={13} />
              <span>Upload</span>
            </button>
          </div>
        </div>

        <div className="panel-scroll code-viewer">
          <table className="code-table mono">
            <tbody>
              {displayedText.split("\n").map((lineText, idx) => {
                const lineNum = idx + 1;
                const originRef = sourceMap[String(lineNum)];
                return (
                  <tr key={lineNum} className={originRef ? "mapped-line" : ""}>
                    <td className="code-ln">{lineNum}</td>
                    <td className="code-text">
                      <pre>{lineText || " "}</pre>
                    </td>
                    <td className="code-origin">
                      {originRef && (
                        <button
                          className="origin-pill mono"
                          onClick={() => {
                            const [gId, nId] = originRef.split(":");
                            onFocusBlock(gId, nId);
                          }}
                          title="Ir para o bloco de origem no Editor Visual"
                        >
                          ← {originRef}
                        </button>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
};
