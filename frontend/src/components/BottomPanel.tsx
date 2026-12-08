import React, { useEffect, useRef, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Hammer,
  Info,
  Loader2,
  MessageSquare,
  Plug,
  PlugZap,
  RefreshCw,
  Send,
  Square,
  Terminal,
  Trash2,
  Upload,
  XCircle,
} from "lucide-react";
import { ideApi } from "../api/client";
import type {
  BuildEnvironmentResponse,
  BuildJobStatus,
  Diagnostic,
  SelectionTarget,
  SerialStatus,
  ValidationReport,
} from "../types/ide";

export type BottomTab = "diagnostics" | "messages" | "build" | "serial";

interface BottomPanelProps {
  validation: ValidationReport;
  messages: Array<{ id: number; time: string; text: string }>;
  activeTab: BottomTab;
  collapsed: boolean;
  onToggleCollapse: () => void;
  onChangeTab: (tab: BottomTab) => void;
  buildEnv: BuildEnvironmentResponse | null;
  buildJob: BuildJobStatus | null;
  building: boolean;
  selectedPort: string;
  onSelectPort: (port: string) => void;
  onRefreshBuildEnv: () => Promise<void>;
  onCompile: () => Promise<void>;
  onUpload: () => Promise<void>;
  onCancelBuild: () => Promise<void>;
  onSelect: (target: SelectionTarget) => void;
  onFocusBlock: (graphId: string, nodeId?: string) => void;
  onOpenSchematic: (componentInstanceId?: string) => void;
}

export const BottomPanel: React.FC<BottomPanelProps> = ({
  validation,
  messages,
  activeTab,
  collapsed,
  onToggleCollapse,
  onChangeTab,
  buildEnv,
  buildJob,
  building,
  selectedPort,
  onSelectPort,
  onRefreshBuildEnv,
  onCompile,
  onUpload,
  onCancelBuild,
  onSelect,
  onFocusBlock,
  onOpenSchematic,
}) => {
  const [serialStatus, setSerialStatus] = useState<SerialStatus>({
    connected: false,
    baud_rate: 115200,
    lines: [],
  });
  const [baudRate, setBaudRate] = useState<number>(115200);
  const [txInput, setTxInput] = useState("");
  const buildLogRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (buildLogRef.current) {
      buildLogRef.current.scrollTop = buildLogRef.current.scrollHeight;
    }
  }, [buildJob?.lines.length]);

  useEffect(() => {
    if (activeTab !== "serial" && !serialStatus.connected) return;
    let alive = true;
    const poll = async () => {
      try {
        const st = await ideApi.getSerialStatus();
        if (alive) setSerialStatus(st);
      } catch {
        // ignore transient poll error
      }
    };
    void poll();
    const timer = window.setInterval(() => void poll(), serialStatus.connected ? 600 : 2500);
    return () => {
      alive = false;
      window.clearInterval(timer);
    };
  }, [activeTab, serialStatus.connected]);

  const jumpToDiagnostic = (diag: Diagnostic) => {
    if (diag.graph_id) {
      onFocusBlock(diag.graph_id, diag.node_id ?? undefined);
      return;
    }
    if (diag.target_kind === "component") {
      onOpenSchematic(diag.target_id ?? undefined);
      return;
    }
    if (diag.target_kind === "schematic") {
      onOpenSchematic();
      return;
    }
    if (diag.gpio !== null && diag.gpio !== undefined) {
      onSelect({ kind: "gpio", gpio: diag.gpio });
    } else if (diag.target_kind === "board") {
      onSelect({ kind: "board" });
    } else if (diag.target_kind === "mcu") {
      onSelect({ kind: "mcu" });
    } else {
      onSelect({ kind: "project" });
    }
  };

  const handleToggleSerial = async () => {
    if (serialStatus.connected) {
      const st = await ideApi.disconnectSerial();
      setSerialStatus(st);
    } else {
      const port = selectedPort || buildEnv?.ports[0]?.port || "";
      if (!port) return;
      const st = await ideApi.connectSerial(port, baudRate);
      setSerialStatus(st);
    }
  };

  const handleSendSerial = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!txInput.trim()) return;
    const st = await ideApi.sendSerial(txInput);
    setSerialStatus(st);
    setTxInput("");
  };

  const selectTab = (next: BottomTab) => {
    onChangeTab(next);
    if (collapsed) {
      onToggleCollapse();
    }
  };

  return (
    <section className={`panel panel-bottom ${collapsed ? "panel-bottom-collapsed" : ""}`}>
      <div className="bottom-tabs">
        <button
          className={`tab-btn ${activeTab === "diagnostics" && !collapsed ? "active" : ""}`}
          onClick={() => selectTab("diagnostics")}
        >
          <AlertTriangle size={13} />
          <span>Diagnósticos</span>
          {validation.error_count > 0 && (
            <span className="count-pill err">{validation.error_count}</span>
          )}
          {validation.warning_count > 0 && (
            <span className="count-pill warn">{validation.warning_count}</span>
          )}
        </button>

        <button
          className={`tab-btn ${activeTab === "messages" && !collapsed ? "active" : ""}`}
          onClick={() => selectTab("messages")}
        >
          <MessageSquare size={13} />
          <span>Mensagens ({messages.length})</span>
        </button>

        <button
          className={`tab-btn ${activeTab === "build" && !collapsed ? "active" : ""}`}
          onClick={() => selectTab("build")}
        >
          {building ? <Loader2 size={13} className="spin" /> : <Hammer size={13} />}
          <span>Compilação PlatformIO</span>
          {buildJob && buildJob.status === "running" && (
            <span className="count-pill run">{buildJob.progress_pct}%</span>
          )}
          {buildJob && buildJob.status === "success" && (
            <span className="count-pill ok">OK</span>
          )}
          {buildJob && (buildJob.status === "failed" || buildJob.status === "blocked") && (
            <span className="count-pill err">ERRO</span>
          )}
          {buildJob && buildJob.status === "cancelled" && (
            <span className="count-pill warn">CANCELADO</span>
          )}
        </button>

        <button
          className={`tab-btn ${activeTab === "serial" && !collapsed ? "active" : ""}`}
          onClick={() => selectTab("serial")}
        >
          <Terminal size={13} />
          <span>Monitor Serial</span>
          {serialStatus.connected && <span className="count-pill ok">ON</span>}
        </button>

        <button
          className="icon-btn"
          style={{ marginLeft: "auto" }}
          onClick={onToggleCollapse}
          title={collapsed ? "Expandir painel inferior" : "Recolher painel inferior"}
        >
          {collapsed ? <ChevronUp size={15} /> : <ChevronDown size={15} />}
        </button>
      </div>

      {!collapsed && <div className="panel-scroll bottom-body">
        {activeTab === "diagnostics" && (
          <>
            {validation.diagnostics.length === 0 ? (
              <div className="diag-empty">
                <CheckCircle2 size={16} />
                <span>Nenhum erro ou aviso de hardware ou grafo detectado.</span>
              </div>
            ) : (
              <div className="diag-list">
                {validation.diagnostics.map((d, idx) => (
                  <div
                    key={`${d.code}-${d.gpio ?? "proj"}-${idx}`}
                    className={`diag-row sev-${d.severity}`}
                    onClick={() => jumpToDiagnostic(d)}
                  >
                    <span className="diag-icon">
                      {d.severity === "error" ? (
                        <XCircle size={14} />
                      ) : d.severity === "warning" ? (
                        <AlertTriangle size={14} />
                      ) : (
                        <Info size={14} />
                      )}
                    </span>
                    <span className="diag-code mono">{d.code}</span>
                    <span className="diag-target mono">
                      {d.graph_id
                        ? d.gpio !== null && d.gpio !== undefined
                          ? `${d.graph_id}:GPIO${d.gpio}`
                          : d.graph_id
                        : d.gpio !== null && d.gpio !== undefined
                          ? `GPIO${d.gpio}`
                          : d.target_kind.toUpperCase()}
                    </span>
                    <span className="diag-msg">
                      {d.message}
                      {d.suggestion ? ` — ${d.suggestion}` : ""}
                    </span>
                  </div>
                ))}
              </div>
            )}
          </>
        )}

        {activeTab === "messages" && (
          <div className="msg-list">
            {messages.map((m) => (
              <div key={m.id} className="msg-row">
                <span className="mono muted">[{m.time}]</span>
                <span>{m.text}</span>
              </div>
            ))}
          </div>
        )}

        {activeTab === "build" && (
          <div className="build-pane">
            <div className="build-bar">
              <span
                className={`chip ${buildEnv?.platformio.available ? "ok" : "warn"}`}
                title={buildEnv?.platformio.executable ?? buildEnv?.platformio.install_hint}
              >
                {buildEnv?.platformio.available
                  ? `PlatformIO: ${buildEnv.platformio.version ?? "OK"}`
                  : "PlatformIO CLI não encontrado"}
              </span>

              <select
                className="compact-select"
                value={selectedPort}
                onChange={(e) => onSelectPort(e.target.value)}
              >
                <option value="">Porta automática (USB)</option>
                {(buildEnv?.ports ?? []).map((p) => (
                  <option key={p.port} value={p.port}>
                    {p.port} {p.description ? `— ${p.description}` : ""}
                  </option>
                ))}
              </select>

              <button
                className="btn-ghost small-btn"
                onClick={() => void onRefreshBuildEnv()}
                title="Atualizar detecção do PlatformIO e portas USB"
              >
                <RefreshCw size={12} />
              </button>

              <button
                className="btn-accent small-btn"
                onClick={() => void onCompile()}
                disabled={building}
              >
                {building ? <Loader2 size={12} className="spin" /> : <Hammer size={12} />}
                <span>{building ? "Compilando..." : "Compilar"}</span>
              </button>

              <button
                className="btn-ghost small-btn"
                onClick={() => void onUpload()}
                disabled={building}
              >
                <Upload size={12} />
                <span>Upload</span>
              </button>

              {building && (
                <button
                  className="btn-danger small-btn"
                  onClick={() => void onCancelBuild()}
                  title="Cancelar processo em andamento"
                >
                  <Square size={11} />
                  <span>Cancelar</span>
                </button>
              )}

              {buildJob && buildJob.status !== "idle" && (
                <span className="mono muted" style={{ marginLeft: "auto", fontSize: 11 }}>
                  {(buildJob.elapsed_ms / 1000).toFixed(1)}s
                  {buildJob.exit_code !== null && buildJob.exit_code !== undefined
                    ? ` · exit ${buildJob.exit_code}`
                    : ""}
                  {buildJob.build_dir ? ` · ${buildJob.build_dir}` : ""}
                </span>
              )}
            </div>

            {buildJob && buildJob.status === "running" && (
              <div className="build-progress-box">
                <div className="build-progress-meta">
                  <span className="strong">
                    <Loader2 size={12} className="spin" style={{ verticalAlign: "-2px", marginRight: 6 }} />
                    {buildJob.stage}
                  </span>
                  <span className="mono">{buildJob.progress_pct}%</span>
                </div>
                <div className="build-progress-track">
                  <div
                    className="build-progress-fill"
                    style={{ width: `${Math.max(4, buildJob.progress_pct)}%` }}
                  />
                </div>
              </div>
            )}

            {buildJob && (buildJob.status === "failed" || buildJob.status === "blocked") && (
              <div className="banner err build-banner">
                <XCircle size={14} />
                <div>
                  <strong>{buildJob.stage}:</strong>{" "}
                  {buildJob.error_summary || "Erro durante compilação. Confira o log abaixo."}
                </div>
              </div>
            )}

            {buildJob && buildJob.status === "success" && (
              <div className="banner ok build-banner">
                <CheckCircle2 size={14} />
                <div>
                  <strong>{buildJob.stage}</strong> em {(buildJob.elapsed_ms / 1000).toFixed(1)}s
                  {buildJob.memory_summary.length > 0
                    ? ` — ${buildJob.memory_summary.join(" · ")}`
                    : ""}
                </div>
              </div>
            )}

            {buildJob && buildJob.status === "cancelled" && (
              <div className="banner warn build-banner">
                <AlertTriangle size={14} />
                <span>{buildJob.error_summary || "Processo cancelado."}</span>
              </div>
            )}

            {buildJob?.diagnostics && buildJob.diagnostics.length > 0 && (
              <div className="diag-list" style={{ marginBottom: 4 }}>
                {buildJob.diagnostics.map((cd, i) => (
                  <div
                    key={i}
                    className={`diag-row sev-${cd.severity}`}
                    onClick={() => {
                      if (cd.source_block) {
                        const [gId, nId] = cd.source_block.split(":");
                        onFocusBlock(gId, nId);
                      }
                    }}
                  >
                    <span className="diag-icon">
                      {cd.severity === "error" ? <XCircle size={13} /> : <AlertTriangle size={13} />}
                    </span>
                    <span className="diag-code mono">
                      {cd.file}:{cd.line}:{cd.column}
                    </span>
                    <span className="diag-target mono">{cd.source_block ?? "C++"}</span>
                    <span className="diag-msg">{cd.message}</span>
                  </div>
                ))}
              </div>
            )}

            <div ref={buildLogRef} className="console-output mono">
              {buildJob && buildJob.lines.length > 0 ? (
                buildJob.lines.map((ln, idx) => {
                  const low = ln.toLowerCase();
                  const cls =
                    low.includes("error:") || low.startsWith("[erro]") || low.includes("failed") || low.includes("***")
                      ? "log-err"
                      : low.includes("warning:")
                        ? "log-warn"
                        : ln.startsWith("$ ") || ln.startsWith("[INFO]")
                          ? "log-cmd"
                          : "";
                  return (
                    <div key={idx} className={cls}>
                      {ln || "\u00A0"}
                    </div>
                  );
                })
              ) : (
                <span className="muted">
                  {buildEnv?.platformio.available
                    ? "Pronto para compilar. Clique em 'Compilar' para ver o progresso ao vivo e o log do PlatformIO."
                    : buildEnv?.platformio.install_hint ?? "Verificando ambiente PlatformIO..."}
                </span>
              )}
            </div>
          </div>
        )}

        {activeTab === "serial" && (
          <div className="build-pane">
            <div className="build-bar">
              <select
                className="compact-select"
                value={selectedPort}
                onChange={(e) => onSelectPort(e.target.value)}
                disabled={serialStatus.connected}
              >
                <option value="">Selecione uma porta COM/TTY...</option>
                {(buildEnv?.ports ?? []).map((p) => (
                  <option key={p.port} value={p.port}>
                    {p.port} {p.description ? `— ${p.description}` : ""}
                  </option>
                ))}
              </select>

              <select
                className="compact-select"
                value={baudRate}
                onChange={(e) => setBaudRate(Number(e.target.value))}
                disabled={serialStatus.connected}
              >
                <option value={9600}>9600 bps</option>
                <option value={57600}>57600 bps</option>
                <option value={115200}>115200 bps</option>
                <option value={921600}>921600 bps</option>
              </select>

              <button
                className="btn-ghost small-btn"
                onClick={() => void onRefreshBuildEnv()}
                title="Atualizar portas seriais"
              >
                <RefreshCw size={12} />
              </button>

              <button
                className={serialStatus.connected ? "btn-danger small-btn" : "btn-accent small-btn"}
                onClick={() => void handleToggleSerial()}
                disabled={!serialStatus.connected && !selectedPort && (buildEnv?.ports.length ?? 0) === 0}
              >
                {serialStatus.connected ? <PlugZap size={12} /> : <Plug size={12} />}
                <span>{serialStatus.connected ? "Desconectar" : "Conectar"}</span>
              </button>

              <button
                className="btn-ghost small-btn"
                onClick={() => void ideApi.clearSerial().then(setSerialStatus)}
                title="Limpar log serial"
              >
                <Trash2 size={12} />
              </button>

              <form onSubmit={handleSendSerial} className="serial-tx-form">
                <input
                  type="text"
                  value={txInput}
                  onChange={(e) => setTxInput(e.target.value)}
                  placeholder="Enviar linha pela Serial..."
                  disabled={!serialStatus.connected}
                />
                <button
                  type="submit"
                  className="btn-ghost small-btn"
                  disabled={!serialStatus.connected}
                >
                  <Send size={12} />
                </button>
              </form>
            </div>

            {serialStatus.error && <div className="banner err">{serialStatus.error}</div>}

            <div className="console-output mono">
              {serialStatus.lines.length === 0 ? (
                <span className="muted">
                  Nenhuma mensagem serial recebida. Conecte um ESP32 via USB e clique em Conectar.
                </span>
              ) : (
                serialStatus.lines.map((ln) => (
                  <div key={ln.id} className={`serial-line dir-${ln.direction}`}>
                    <span className="muted">[{ln.timestamp}]</span>{" "}
                    <span className="serial-dir">{ln.direction.toUpperCase()}</span> {ln.text}
                  </div>
                ))
              )}
            </div>
          </div>
        )}
      </div>}
    </section>
  );
};
