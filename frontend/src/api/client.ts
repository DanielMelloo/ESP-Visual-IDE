import type {
  BoardDefinition,
  GpioConfig,
  LoadedPackage,
  ProjectFeatures,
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
  openProjectJson: (jsonData: unknown) =>
    request<WorkspaceSnapshot>("/api/project/open-json", {
      method: "POST",
      body: JSON.stringify(jsonData),
    }),
  exportProjectJson: () => request<unknown>("/api/project/export"),
};
