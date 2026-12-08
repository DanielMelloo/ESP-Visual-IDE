import React, { useEffect, useRef, useState } from "react";
import {
  Cpu,
  Download,
  Package,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  Upload,
  X,
} from "lucide-react";
import { ideApi } from "../api/client";
import type { BoardDefinition, LoadedPackage } from "../types/ide";

interface NewProjectModalProps {
  open: boolean;
  onClose: () => void;
  onCreate: (payload: {
    name: string;
    description: string;
    board_id: string;
    framework: string;
  }) => Promise<void>;
}

export const NewProjectModal: React.FC<NewProjectModalProps> = ({
  open,
  onClose,
  onCreate,
}) => {
  const [boards, setBoards] = useState<BoardDefinition[]>([]);
  const [name, setName] = useState("Novo Projeto ESP32");
  const [description, setDescription] = useState("");
  const [boardId, setBoardId] = useState("");
  const [framework, setFramework] = useState("arduino");
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    if (!open) return;
    void ideApi.listBoards().then((list) => {
      setBoards(list);
      if (list.length > 0 && !boardId) {
        setBoardId(list[0].id);
      }
    });
  }, [open]);

  if (!open) return null;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!boardId) return;
    setSubmitting(true);
    try {
      await onCreate({ name: name.trim() || "Novo Projeto", description, board_id: boardId, framework });
      onClose();
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()}>
        <div className="modal-header">
          <h3>Novo Projeto Embarcado</h3>
          <button className="icon-btn" onClick={onClose}>
            <X size={16} />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="modal-body">
          <label className="field">
            <span>Nome do projeto</span>
            <input
              type="text"
              value={name}
              onChange={(e) => setName(e.target.value)}
              required
            />
          </label>

          <label className="field">
            <span>Placa de desenvolvimento</span>
            <select value={boardId} onChange={(e) => setBoardId(e.target.value)} required>
              {boards.map((b) => (
                <option key={b.id} value={b.id}>
                  {b.manufacturer} {b.model} ({b.pin_count} pinos · {b.provenance.verification_status})
                </option>
              ))}
            </select>
          </label>

          <label className="field">
            <span>Framework</span>
            <select value={framework} onChange={(e) => setFramework(e.target.value)}>
              <option value="arduino">Arduino Framework (PlatformIO)</option>
              <option value="espidf">ESP-IDF</option>
            </select>
          </label>

          <label className="field">
            <span>Descrição</span>
            <textarea
              rows={2}
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder="Objetivo do firmware e hardware conectado..."
            />
          </label>

          <div className="modal-actions">
            <button type="button" className="btn-ghost" onClick={onClose}>
              Cancelar
            </button>
            <button type="submit" className="btn-accent" disabled={submitting}>
              {submitting ? "Criando..." : "Criar Projeto"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
};

interface PackageManagerModalProps {
  open: boolean;
  onClose: () => void;
  onPackagesChanged: () => Promise<void>;
}

export const PackageManagerModal: React.FC<PackageManagerModalProps> = ({
  open,
  onClose,
  onPackagesChanged,
}) => {
  const [packages, setPackages] = useState<LoadedPackage[]>([]);
  const [errors, setErrors] = useState<string[]>([]);
  const [folderPath, setFolderPath] = useState("");
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [errMsg, setErrMsg] = useState<string | null>(null);
  const zipInputRef = useRef<HTMLInputElement>(null);
  const kicadInputRef = useRef<HTMLInputElement>(null);

  const load = async () => {
    const res = await ideApi.listPackages();
    setPackages(res.packages);
    setErrors(res.errors);
  };

  useEffect(() => {
    if (open) {
      setStatusMsg(null);
      setErrMsg(null);
      void load();
    }
  }, [open]);

  if (!open) return null;

  const handleImportPath = async () => {
    if (!folderPath.trim()) return;
    setErrMsg(null);
    setStatusMsg(null);
    try {
      const pkg = await ideApi.importPackagePath(folderPath.trim());
      setStatusMsg(`Pacote '${pkg.manifest.name}' v${pkg.manifest.version} importado (${pkg.trust_level}).`);
      setFolderPath("");
      await load();
      await onPackagesChanged();
    } catch (err) {
      setErrMsg(err instanceof Error ? err.message : String(err));
    }
  };

  const handleImportZip = async (file: File) => {
    setErrMsg(null);
    setStatusMsg(null);
    try {
      const pkg = await ideApi.importPackageZip(file);
      setStatusMsg(`Pacote ZIP '${pkg.manifest.name}' v${pkg.manifest.version} importado (${pkg.trust_level}).`);
      await load();
      await onPackagesChanged();
    } catch (err) {
      setErrMsg(err instanceof Error ? err.message : String(err));
    }
  };

  const handleImportKicad = async (file: File) => {
    setErrMsg(null);
    setStatusMsg(null);
    try {
      const pkg = await ideApi.importKicadSym(file);
      setStatusMsg(
        `Símbolos KiCad importados como '${pkg.manifest.name}' (${pkg.loaded_components.length} componente(s), status unverified/untrusted).`
      );
      await load();
      await onPackagesChanged();
    } catch (err) {
      setErrMsg(err instanceof Error ? err.message : String(err));
    }
  };

  const handleReload = async () => {
    await ideApi.reloadPackages();
    await load();
    await onPackagesChanged();
    setStatusMsg("Pacotes recarregados do disco.");
  };

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal modal-wide" onClick={(e) => e.stopPropagation()}>
        <div className="modal-header">
          <div className="hero-title">
            <Package size={16} />
            <h3>Gerenciador de Pacotes de Hardware</h3>
          </div>
          <button className="icon-btn" onClick={onClose}>
            <X size={16} />
          </button>
        </div>

        <div className="modal-body">
          <div className="pkg-import-bar">
            <input
              type="text"
              value={folderPath}
              onChange={(e) => setFolderPath(e.target.value)}
              placeholder="Caminho de pasta ou .zip contendo package.json..."
            />
            <button className="btn-accent" onClick={() => void handleImportPath()}>
              Importar Caminho
            </button>
            <button
              className="btn-ghost"
              onClick={() => zipInputRef.current?.click()}
            >
              <Upload size={14} />
              <span>.ZIP</span>
            </button>
            <input
              ref={zipInputRef}
              type="file"
              accept=".zip"
              style={{ display: "none" }}
              onChange={(e) => {
                const f = e.target.files?.[0];
                if (f) void handleImportZip(f);
                e.target.value = "";
              }}
            />
            <button
              className="btn-ghost"
              onClick={() => kicadInputRef.current?.click()}
              title="Importar símbolos KiCad (.kicad_sym) como componentes unverified"
            >
              <Cpu size={14} />
              <span>KiCad .sym</span>
            </button>
            <input
              ref={kicadInputRef}
              type="file"
              accept=".kicad_sym"
              style={{ display: "none" }}
              onChange={(e) => {
                const f = e.target.files?.[0];
                if (f) void handleImportKicad(f);
                e.target.value = "";
              }}
            />
            <button className="btn-ghost" onClick={() => void handleReload()} title="Recarregar">
              <RefreshCw size={14} />
            </button>
          </div>

          {statusMsg && <div className="banner ok">{statusMsg}</div>}
          {errMsg && <div className="banner err">{errMsg}</div>}
          {errors.map((e, i) => (
            <div key={i} className="banner err">
              {e}
            </div>
          ))}

          <div className="pkg-list">
            {packages.map((pkg) => (
              <div key={pkg.manifest.id} className="pkg-card">
                <div className="pkg-card-head">
                  <div>
                    <strong>{pkg.manifest.name}</strong>{" "}
                    <span className="mono muted">
                      ({pkg.manifest.id} · v{pkg.manifest.version})
                    </span>
                  </div>
                  <span className={`trust-badge trust-${pkg.trust_level}`}>
                    {pkg.trust_level === "builtin" ? (
                      <ShieldCheck size={12} />
                    ) : (
                      <ShieldAlert size={12} />
                    )}
                    {pkg.trust_level}
                  </span>
                </div>
                <p className="card-note">{pkg.manifest.description}</p>
                <div className="chip-row" style={{ alignItems: "center" }}>
                  <span className="chip">MCUs: {pkg.loaded_mcus.length}</span>
                  <span className="chip">Placas: {pkg.loaded_boards.length}</span>
                  <span className="chip">Componentes: {pkg.loaded_components.length}</span>
                  <span className="chip accent">
                    Adaptadores: {pkg.loaded_adapters?.length ?? 0}
                  </span>
                  <a
                    className="btn-ghost small-btn"
                    style={{ marginLeft: "auto", textDecoration: "none" }}
                    href={`/api/packages/${encodeURIComponent(pkg.manifest.id)}/export-zip`}
                    download={`${pkg.manifest.id}.zip`}
                    title="Exportar pacote comunitário em .zip"
                  >
                    <Download size={12} />
                    <span>Exportar .ZIP</span>
                  </a>
                </div>
                {pkg.warnings.map((w, idx) => (
                  <p key={idx} className="pkg-warn">
                    ⚠ {w}
                  </p>
                ))}
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
};
