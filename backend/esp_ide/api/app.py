"""FastAPI application exposing hardware, packages, project state, tree, and validation."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from esp_ide import __version__
from esp_ide.components.registry import ComponentRegistry
from esp_ide.hardware.models import BoardDefinition, McuDefinition
from esp_ide.hardware.registry import HardwareRegistry
from esp_ide.packages.loader import PackageLoadError, PackageManager
from esp_ide.packages.models import LoadedPackage
from esp_ide.project.models import (
    GpioConfig,
    GpioMode,
    InitialState,
    ProjectFeatures,
    ProjectModel,
    ProjectTreeNode,
    PullMode,
)
from esp_ide.project.store import (
    build_project_tree,
    create_project_for_board,
    load_project_file,
    save_project_file,
)
from esp_ide.validation.engine import validate_project
from esp_ide.validation.models import ValidationReport


def resolve_repo_root() -> Path:
    # backend/esp_ide/api/app.py -> repo root is 3 parents up from backend/
    return Path(__file__).resolve().parents[3]


class WorkspaceSnapshot(BaseModel):
    project: ProjectModel
    board: BoardDefinition | None
    mcu: McuDefinition | None
    tree: ProjectTreeNode
    validation: ValidationReport
    project_file_path: str | None = None
    packages_count: int = 0


class NewProjectRequest(BaseModel):
    name: str = Field(default="Novo Projeto ESP32", min_length=1)
    description: str = ""
    board_id: str
    framework: str = "arduino"


class UpdateProjectRequest(BaseModel):
    name: str | None = None
    description: str | None = None
    author: str | None = None
    features: ProjectFeatures | None = None


class UpdateGpioRequest(BaseModel):
    alias: str | None = None
    mode: GpioMode | None = None
    initial_state: InitialState | None = None
    pull: PullMode | None = None
    pwm_frequency_hz: int | None = None
    pwm_resolution_bits: int | None = None
    notes: str | None = None


class SaveProjectRequest(BaseModel):
    path: str = Field(..., min_length=1)


class OpenProjectPathRequest(BaseModel):
    path: str = Field(..., min_length=1)


class ImportPackagePathRequest(BaseModel):
    path: str = Field(..., min_length=1)


class IdeRuntime:
    """Holds registries, package manager, and active project state."""

    def __init__(
        self,
        builtin_packages_dir: Path,
        user_packages_dir: Path,
    ) -> None:
        self.hardware_registry = HardwareRegistry()
        self.component_registry = ComponentRegistry()
        self.package_manager = PackageManager(
            builtin_dir=builtin_packages_dir,
            user_dir=user_packages_dir,
            hardware_registry=self.hardware_registry,
            component_registry=self.component_registry,
        )
        self.package_manager.reload_all()
        self.project_file_path: Path | None = None
        self.project: ProjectModel = self._create_initial_project()

    def _create_initial_project(self) -> ProjectModel:
        boards = self.hardware_registry.list_boards()
        if not boards:
            raise RuntimeError("Nenhum pacote de placa encontrado em packages/.")
        default_board = (
            self.hardware_registry.get_board("doit.esp32-devkit-v1-30pin") or boards[0]
        )
        mcu = self.hardware_registry.get_mcu(default_board.mcu_id)
        if mcu is None:
            raise RuntimeError(f"MCU '{default_board.mcu_id}' não encontrado.")
        package_id = self.hardware_registry.package_for_board(default_board.id) or "unknown"
        project = create_project_for_board(
            name="Blink ESP32 DevKit V1",
            board=default_board,
            mcu=mcu,
            package_id=package_id,
            description="Projeto inicial de referência na Fase 1 (ESP32 DevKit V1 30 pinos).",
        )
        # Pre-configure GPIO2 (onboard LED) as a friendly starter example
        project.set_gpio_config(
            GpioConfig(
                gpio=2,
                alias="LED_ONBOARD",
                mode=GpioMode.DIGITAL_OUT,
                initial_state=InitialState.LOW,
                notes="LED azul onboard da placa DOIT ESP32 DEVKIT V1.",
            )
        )
        return project

    def snapshot(self) -> WorkspaceSnapshot:
        board = self.hardware_registry.get_board(self.project.board.board_id)
        mcu = (
            self.hardware_registry.get_mcu(board.mcu_id)
            if board is not None
            else self.hardware_registry.get_mcu(self.project.board.mcu_id)
        )
        validation = validate_project(self.project, board, mcu)
        tree = build_project_tree(self.project, board, mcu, validation.diagnostics)
        return WorkspaceSnapshot(
            project=self.project,
            board=board,
            mcu=mcu,
            tree=tree,
            validation=validation,
            project_file_path=str(self.project_file_path) if self.project_file_path else None,
            packages_count=len(self.package_manager.list_packages()),
        )


def create_app(
    builtin_packages_dir: Path | None = None,
    user_packages_dir: Path | None = None,
    frontend_dist_dir: Path | None = None,
) -> FastAPI:
    repo_root = resolve_repo_root()
    builtin_dir = builtin_packages_dir or (repo_root / "packages")
    user_dir = user_packages_dir or (repo_root / ".espide_user_packages")
    dist_dir = frontend_dist_dir or (repo_root / "frontend" / "dist")

    runtime = IdeRuntime(builtin_packages_dir=builtin_dir, user_packages_dir=user_dir)

    app = FastAPI(title="ESP Visual IDE API", version=__version__)
    app.state.runtime = runtime

    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "http://localhost:8765",
            "http://127.0.0.1:8765",
        ],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "version": __version__,
            "boards_loaded": len(runtime.hardware_registry.list_boards()),
            "mcus_loaded": len(runtime.hardware_registry.list_mcus()),
            "packages_loaded": len(runtime.package_manager.list_packages()),
        }

    @app.get("/api/workspace", response_model=WorkspaceSnapshot)
    def get_workspace() -> WorkspaceSnapshot:
        return runtime.snapshot()

    @app.get("/api/hardware/boards", response_model=list[BoardDefinition])
    def list_boards() -> list[BoardDefinition]:
        return runtime.hardware_registry.list_boards()

    @app.get("/api/hardware/boards/{board_id}")
    def get_board(board_id: str) -> dict[str, Any]:
        pair = runtime.hardware_registry.get_board_with_mcu(board_id)
        if pair is None:
            raise HTTPException(status_code=404, detail=f"Placa '{board_id}' não encontrada.")
        board, mcu = pair
        return {
            "board": board.model_dump(mode="json"),
            "mcu": mcu.model_dump(mode="json"),
            "package_id": runtime.hardware_registry.package_for_board(board.id),
        }

    @app.get("/api/hardware/mcus", response_model=list[McuDefinition])
    def list_mcus() -> list[McuDefinition]:
        return runtime.hardware_registry.list_mcus()

    @app.get("/api/components")
    def list_components() -> list[dict[str, Any]]:
        return [c.model_dump(mode="json") for c in runtime.component_registry.list_components()]

    @app.get("/api/packages")
    def list_packages() -> dict[str, Any]:
        return {
            "packages": [p.model_dump(mode="json") for p in runtime.package_manager.list_packages()],
            "errors": runtime.package_manager.load_errors,
        }

    @app.post("/api/packages/reload")
    def reload_packages() -> dict[str, Any]:
        pkgs = runtime.package_manager.reload_all()
        return {
            "packages": [p.model_dump(mode="json") for p in pkgs],
            "errors": runtime.package_manager.load_errors,
            "workspace": runtime.snapshot().model_dump(mode="json"),
        }

    @app.post("/api/packages/import", response_model=LoadedPackage)
    def import_package_path(payload: ImportPackagePathRequest) -> LoadedPackage:
        try:
            return runtime.package_manager.import_package_from_path(Path(payload.path))
        except PackageLoadError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/packages/import-zip", response_model=LoadedPackage)
    async def import_package_zip(file: UploadFile = File(...)) -> LoadedPackage:
        if not file.filename or not file.filename.lower().endswith(".zip"):
            raise HTTPException(status_code=400, detail="Envie um arquivo .zip contendo package.json.")
        data = await file.read()
        with tempfile.TemporaryDirectory() as tmp:
            zip_path = Path(tmp) / file.filename
            zip_path.write_bytes(data)
            try:
                return runtime.package_manager.import_package_from_path(zip_path)
            except PackageLoadError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/project/new", response_model=WorkspaceSnapshot)
    def new_project(payload: NewProjectRequest) -> WorkspaceSnapshot:
        pair = runtime.hardware_registry.get_board_with_mcu(payload.board_id)
        if pair is None:
            raise HTTPException(status_code=404, detail=f"Placa '{payload.board_id}' não encontrada.")
        board, mcu = pair
        package_id = runtime.hardware_registry.package_for_board(board.id) or "unknown"
        runtime.project = create_project_for_board(
            name=payload.name,
            board=board,
            mcu=mcu,
            package_id=package_id,
            framework=payload.framework,
            description=payload.description,
        )
        runtime.project_file_path = None
        return runtime.snapshot()

    @app.patch("/api/project/metadata", response_model=WorkspaceSnapshot)
    def update_project_metadata(payload: UpdateProjectRequest) -> WorkspaceSnapshot:
        if payload.name is not None:
            runtime.project.metadata.name = payload.name
        if payload.description is not None:
            runtime.project.metadata.description = payload.description
        if payload.author is not None:
            runtime.project.metadata.author = payload.author
        if payload.features is not None:
            runtime.project.features = payload.features
        return runtime.snapshot()

    @app.put("/api/project/gpios/{gpio_number}", response_model=WorkspaceSnapshot)
    def update_gpio(gpio_number: int, payload: UpdateGpioRequest) -> WorkspaceSnapshot:
        current = runtime.project.get_gpio_config(gpio_number) or GpioConfig(gpio=gpio_number)
        updated = current.model_copy(
            update={k: v for k, v in payload.model_dump(exclude_unset=True).items()}
        )
        runtime.project.set_gpio_config(updated)
        return runtime.snapshot()

    @app.post("/api/project/save")
    def save_project(payload: SaveProjectRequest) -> dict[str, Any]:
        target = save_project_file(runtime.project, Path(payload.path))
        runtime.project_file_path = target
        return {
            "saved_path": str(target),
            "workspace": runtime.snapshot().model_dump(mode="json"),
        }

    @app.post("/api/project/open", response_model=WorkspaceSnapshot)
    def open_project_from_path(payload: OpenProjectPathRequest) -> WorkspaceSnapshot:
        path = Path(payload.path)
        if not path.is_file():
            raise HTTPException(status_code=404, detail=f"Arquivo não encontrado: '{path}'.")
        try:
            runtime.project = load_project_file(path)
            runtime.project_file_path = path.resolve()
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(status_code=400, detail=f"Projeto inválido: {exc}") from exc
        return runtime.snapshot()

    @app.post("/api/project/open-json", response_model=WorkspaceSnapshot)
    def open_project_json(payload: dict[str, Any]) -> WorkspaceSnapshot:
        try:
            runtime.project = ProjectModel.model_validate(payload)
            runtime.project_file_path = None
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(status_code=400, detail=f"JSON de projeto inválido: {exc}") from exc
        return runtime.snapshot()

    @app.get("/api/project/export")
    def export_project() -> JSONResponse:
        return JSONResponse(content=runtime.project.model_dump(mode="json"))

    # Serve production React build when available
    if dist_dir.is_dir():
        assets_dir = dist_dir / "assets"
        if assets_dir.is_dir():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

        @app.get("/{full_path:path}")
        def serve_spa(full_path: str) -> FileResponse:
            candidate = (dist_dir / full_path).resolve()
            try:
                candidate.relative_to(dist_dir.resolve())
                if candidate.is_file():
                    return FileResponse(candidate)
            except ValueError:
                pass
            return FileResponse(dist_dir / "index.html")

    return app
