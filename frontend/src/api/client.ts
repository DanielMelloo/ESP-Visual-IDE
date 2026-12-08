import type {
  BlockDefinition,
  BlockNode,
  BoardDefinition,
  BuildEnvironmentResponse,
  BuildJobStatus,
  BuildResult,
  CodegenPreviewResponse,
  ComponentDefinition,
  DataType,
  GpioConfig,
  GraphEdge,
  ImportEspResponse,
  LoadedPackage,
  ProjectFeatures,
  SchematicNode,
  SchematicWire,
  SerialStatus,
  WorkspaceSnapshot,
} from "../types/ide";

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, {
    headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
    ...init,
  });
  if (!res.ok) {
    let detail = `Erro HTTP ${res.status}`;
    try {
      const body = await res.json();
      if (body?.detail) detail = String(body.detail);
    } catch {
      // ignore parse failure
    }
    throw new Error(detail);
  }
  return (await res.json()) as T;
}

export const ideApi = {
  getWorkspace: () => request<WorkspaceSnapshot>("/api/workspace"),
  getBlockCatalog: () => request<BlockDefinition[]>("/api/blocks/catalog"),
  listComponents: () => request<ComponentDefinition[]>("/api/components"),
  listBoards: () => request<BoardDefinition[]>("/api/hardware/boards"),
  listPackages: () =>
    request<{ packages: LoadedPackage[]; errors: string[] }>("/api/packages"),
  reloadPackages: () =>
    request<{
      packages: LoadedPackage[];
      errors: string[];
      workspace: WorkspaceSnapshot;
    }>("/api/packages/reload", { method: "POST" }),
  importPackagePath: (path: string) =>
    request<LoadedPackage>("/api/packages/import", {
      method: "POST",
      body: JSON.stringify({ path }),
    }),
  importPackageZip: async (file: File): Promise<LoadedPackage> => {
    const form = new FormData();
    form.append("file", file);
    const res = await fetch("/api/packages/import-zip", {
      method: "POST",
      body: form,
    });
    if (!res.ok) {
      const body = await res.json().catch(() => ({}));
      throw new Error(body?.detail || `Erro HTTP ${res.status}`);
    }
    return (await res.json()) as LoadedPackage;
  },
  importKicadSym: async (file: File): Promise<LoadedPackage> => {
    const form = new FormData();
    form.append("file", file);
    const res = await fetch("/api/importers/kicad-sym", {
      method: "POST",
      body: form,
    });
    if (!res.ok) {
      const body = await res.json().catch(() => ({}));
      throw new Error(body?.detail || `Erro HTTP ${res.status}`);
    }
    return (await res.json()) as LoadedPackage;
  },
  newProject: (payload: {
    name: string;
    description: string;
    board_id: string;
    framework: string;
  }) =>
    request<WorkspaceSnapshot>("/api/project/new", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateProjectMetadata: (payload: {
    name?: string;
    description?: string;
    author?: string;
    features?: ProjectFeatures;
  }) =>
    request<WorkspaceSnapshot>("/api/project/metadata", {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  updateGpio: (gpio: number, payload: Partial<GpioConfig>) =>
    request<WorkspaceSnapshot>(`/api/project/gpios/${gpio}`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }),
  updateGraph: (graphId: string, payload: { nodes: BlockNode[]; edges: GraphEdge[] }) =>
    request<WorkspaceSnapshot>(`/api/project/graphs/${graphId}`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }),
  createGraph: (payload: { name: string; kind: "event" | "interrupt" | "timer" | "function" }) =>
    request<WorkspaceSnapshot>("/api/project/graphs", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  createVariable: (payload: {
    name: string;
    data_type: DataType;
    initial_value: unknown;
    is_const?: boolean;
    notes?: string;
  }) =>
    request<WorkspaceSnapshot>("/api/project/variables", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateVariable: (
    variableId: string,
    payload: {
      name?: string;
      data_type?: DataType;
      initial_value?: unknown;
      is_const?: boolean;
      notes?: string;
    }
  ) =>
    request<WorkspaceSnapshot>(`/api/project/variables/${variableId}`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }),
  deleteVariable: (variableId: string) =>
    request<WorkspaceSnapshot>(`/api/project/variables/${variableId}`, {
      method: "DELETE",
    }),
  openProjectJson: (jsonData: unknown) =>
    request<WorkspaceSnapshot>("/api/project/open-json", {
      method: "POST",
      body: JSON.stringify(jsonData),
    }),
  exportProjectJson: () => request<unknown>("/api/project/export"),
  pickFolder: () =>
    request<{ path: string | null }>("/api/system/pick-folder", { method: "POST" }),
  importEspPath: (path: string, prefer_espide_json = true) =>
    request<ImportEspResponse>("/api/project/import-esp", {
      method: "POST",
      body: JSON.stringify({ path, prefer_espide_json }),
    }),
  importEspUpload: async (file: File): Promise<ImportEspResponse> => {
    const form = new FormData();
    form.append("file", file);
    const res = await fetch("/api/project/import-esp-upload", {
      method: "POST",
      body: form,
    });
    if (!res.ok) {
      const body = await res.json().catch(() => ({}));
      throw new Error(body?.detail || `Erro HTTP ${res.status}`);
    }
    return (await res.json()) as ImportEspResponse;
  },
  exportEspFolder: (path: string, include_espide_json = true) =>
    request<{
      exported_dir: string;
      files: string[];
      espide_json_path?: string | null;
      valid: boolean;
    }>("/api/project/export-esp-folder", {
      method: "POST",
      body: JSON.stringify({ path, include_espide_json }),
    }),

  // Phase 3: Codegen, Build & Serial Monitor
  generateCode: () => request<CodegenPreviewResponse>("/api/codegen/generate"),
  getBuildStatus: () => request<BuildEnvironmentResponse>("/api/build/status"),
  getBuildJob: () => request<BuildJobStatus>("/api/build/job"),
  startBuildJob: (payload: { action: "compile" | "upload"; port?: string; force?: boolean }) =>
    request<BuildJobStatus>("/api/build/start", {
      method: "POST",
      body: JSON.stringify({
        action: payload.action,
        port: payload.port || null,
        force: Boolean(payload.force),
      }),
    }),
  cancelBuildJob: () =>
    request<BuildJobStatus>("/api/build/cancel", { method: "POST" }),
  compileFirmware: (force = false) =>
    request<BuildResult>("/api/build/compile", {
      method: "POST",
      body: JSON.stringify({ force }),
    }),
  uploadFirmware: (port?: string, force = false) =>
    request<BuildResult>("/api/build/upload", {
      method: "POST",
      body: JSON.stringify({ port: port || null, force }),
    }),
  getSerialStatus: () => request<SerialStatus>("/api/serial/status"),
  connectSerial: (port: string, baud_rate: number) =>
    request<SerialStatus>("/api/serial/connect", {
      method: "POST",
      body: JSON.stringify({ port, baud_rate }),
    }),
  disconnectSerial: () =>
    request<SerialStatus>("/api/serial/disconnect", { method: "POST" }),
  sendSerial: (text: string) =>
    request<SerialStatus>("/api/serial/send", {
      method: "POST",
      body: JSON.stringify({ text }),
    }),
  clearSerial: () =>
    request<SerialStatus>("/api/serial/clear", { method: "POST" }),

  // Phase 4: Components & Electrical Schematic
  addComponent: (payload: {
    component_id: string;
    name?: string;
    gpio_bindings?: Record<string, number>;
    add_to_schematic?: boolean;
  }) =>
    request<WorkspaceSnapshot>("/api/project/components", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateComponent: (
    instanceId: string,
    payload: { name?: string; gpio_bindings?: Record<string, number>; notes?: string }
  ) =>
    request<WorkspaceSnapshot>(`/api/project/components/${instanceId}`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }),
  deleteComponent: (instanceId: string) =>
    request<WorkspaceSnapshot>(`/api/project/components/${instanceId}`, {
      method: "DELETE",
    }),
  updateSchematic: (payload: { nodes: SchematicNode[]; wires: SchematicWire[] }) =>
    request<WorkspaceSnapshot>("/api/project/schematic", {
      method: "PUT",
      body: JSON.stringify(payload),
    }),
  updateWire: (
    wireId: string,
    payload: { physical_verified?: boolean; net_label?: string; wire_kind?: string; notes?: string }
  ) =>
    request<WorkspaceSnapshot>(`/api/project/schematic/wires/${wireId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
};
