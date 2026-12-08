import React, { useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  Hammer,
  Info,
  MessageSquare,
  Terminal,
  XCircle,
} from "lucide-react";
import type { Diagnostic, SelectionTarget, ValidationReport } from "../types/ide";

interface BottomPanelProps {
  validation: ValidationReport;
  messages: Array<{ id: number; time: string; text: string }>;
  onSelect: (target: SelectionTarget) => void;
  onFocusBlock: (graphId: string, nodeId?: string) => void;
}

type BottomTab = "diagnostics" | "messages" | "build" | "serial";

export const BottomPanel: React.FC<BottomPanelProps> = ({
  validation,
  messages,
  onSelect,
  onFocusBlock,
}) => {
  const [tab, setTab] = useState<BottomTab>("diagnostics");

  const jumpToDiagnostic = (diag: Diagnostic) => {
    if (diag.graph_id) {
      onFocusBlock(diag.graph_id, diag.node_id ?? undefined);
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

  return (
    <section className="panel panel-bottom">
      <div className="bottom-tabs">
        <button
          className={`tab-btn ${tab === "diagnostics" ? "active" : ""}`}
          onClick={() => setTab("diagnostics")}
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
          className={`tab-btn ${tab === "messages" ? "active" : ""}`}
          onClick={() => setTab("messages")}
        >
          <MessageSquare size={13} />
          <span>Mensagens ({messages.length})</span>
        </button>

        <button
          className={`tab-btn ${tab === "build" ? "active" : ""}`}
          onClick={() => setTab("build")}
        >
          <Hammer size={13} />
          <span>Compilação PlatformIO</span>
          <span className="soon-tag">Fase 3</span>
        </button>

        <button
          className={`tab-btn ${tab === "serial" ? "active" : ""}`}
          onClick={() => setTab("serial")}
        >
          <Terminal size={13} />
          <span>Monitor Serial</span>
          <span className="soon-tag">Fase 3</span>
        </button>
      </div>

      <div className="panel-scroll bottom-body">
        {tab === "diagnostics" && (
          <>
            {validation.diagnostics.length === 0 ? (
              <div className="diag-empty">
                <CheckCircle2 size={16} />
                <span>Nenhum erro ou aviso de hardware detectado.</span>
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

        {tab === "messages" && (
          <div className="msg-list">
            {messages.map((m) => (
              <div key={m.id} className="msg-row">
                <span className="mono muted">[{m.time}]</span>
                <span>{m.text}</span>
              </div>
            ))}
          </div>
        )}

        {tab === "build" && (
          <div className="diag-empty muted">
            Integração com PlatformIO CLI será ativada na Fase 3 (IR/AST → C++ → Build & Upload).
          </div>
        )}

        {tab === "serial" && (
          <div className="diag-empty muted">
            Monitor Serial USB (115200 bps) será integrado na Fase 3 junto ao fluxo de upload.
          </div>
        )}
      </div>
    </section>
  );
};
