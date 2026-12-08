"""FastAPI application exposing hardware, packages, project state, tree, and validation."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from esp_ide import __version__
from esp_ide.adapters.registry import AdapterRegistry
from esp_ide.blocks.models import (
    BlockDefinition,
    BlockNode,
    DataType,
    GraphEdge,
    NodePosition,
    PortKind,
    ProjectVariable,
)
from esp_ide.build.job_manager import BuildJobManager, BuildJobStatus
from esp_ide.build.platformio import (
    BuildResult,
    PlatformIOStatus,
    SerialPortInfo,
    detect_platformio,
    list_serial_ports,
    run_platformio_action,
)
from esp_ide.build.serial_monitor import SerialMonitorManager, SerialStatus
from esp_ide.codegen import CodegenResult
from esp_ide.codegen.cpp_generator import (
    export_platformio_zip_bytes,
    generate_cpp_project,
    materialize_codegen_to_dir,
)
from esp_ide.codegen.ir import ProgramIR
from esp_ide.codegen.ir_builder import build_program_ir
from esp_ide.components.registry import ComponentRegistry
from esp_ide.hardware.models import BoardDefinition, McuDefinition
from esp_ide.hardware.registry import HardwareRegistry
from esp_ide.importers.esp_project import (
    EspImportReport,
    EspProjectImportError,
    import_existing_esp_project,
)
from esp_ide.importers.kicad_sym import KiCadImportError, import_kicad_sym_as_package
from esp_ide.packages.loader import PackageLoadError, PackageManager
from esp_ide.packages.models import LoadedPackage
from esp_ide.project.models import (
    GpioConfig,
    GpioMode,
    GraphContainer,
    InitialState,
    ProjectComponentInstance,
    ProjectFeatures,
    ProjectModel,
    ProjectTreeNode,
    PullMode,
    SchematicModel,
    SchematicNode,
    SchematicNodeKind,
    SchematicWire,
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


class UpdateGraphRequest(BaseModel):
    nodes: list[BlockNode]
    edges: list[GraphEdge]


class CreateVariableRequest(BaseModel):
    name: str = Field(..., pattern=r"^[A-Za-z_][A-Za-z0-9_]*$")
    data_type: DataType = DataType.INT
    initial_value: Any = 0
    is_const: bool = False
    notes: str = ""


class UpdateVariableRequest(BaseModel):
    name: str | None = Field(default=None, pattern=r"^[A-Za-z_][A-Za-z0-9_]*$")
    data_type: DataType | None = None
    initial_value: Any = None
    is_const: bool | None = None
    notes: str | None = None


class CreateGraphRequest(BaseModel):
    name: str = Field(..., min_length=1)
    kind: str = Field(..., pattern=r"^(event|interrupt|timer|function)$")


class CodegenPreviewResponse(BaseModel):
    valid: bool
    validation: ValidationReport
    ir: ProgramIR
    codegen: CodegenResult


class BuildEnvironmentResponse(BaseModel):
    platformio: PlatformIOStatus
    ports: list[SerialPortInfo]


class BuildActionRequest(BaseModel):
    port: str | None = None
    force: bool = False


class StartBuildJobRequest(BaseModel):
    action: str = Field(default="compile", pattern=r"^(compile|upload)$")
    port: str | None = None
    force: bool = False


class SerialConnectRequest(BaseModel):
    port: str = Field(..., min_length=1)
    baud_rate: int = Field(default=115200, ge=300, le=2_000_000)


class SerialSendRequest(BaseModel):
    text: str


class AddComponentRequest(BaseModel):
    component_id: str
    name: str | None = None
    gpio_bindings: dict[str, int] = Field(default_factory=dict)
    add_to_schematic: bool = True
    notes: str = ""


class UpdateComponentRequest(BaseModel):
    name: str | None = None
    gpio_bindings: dict[str, int] | None = None
    notes: str | None = None


class UpdateSchematicRequest(BaseModel):
    nodes: list[SchematicNode]
    wires: list[SchematicWire]


class UpdateWireRequest(BaseModel):
    physical_verified: bool | None = None
    net_label: str | None = None
    wire_kind: str | None = None
    notes: str | None = None


class ImportEspPathRequest(BaseModel):
    path: str = Field(..., min_length=1)
    prefer_espide_json: bool = True


class ImportEspResponse(BaseModel):
    workspace: WorkspaceSnapshot
    report: EspImportReport


class ExportEspFolderRequest(BaseModel):
    path: str = Field(..., min_length=1)
    include_espide_json: bool = True


class IdeRuntime:
    """Holds registries, package manager, and active project state."""

    def __init__(
        self,
        builtin_packages_dir: Path,
        user_packages_dir: Path,
        build_workspace_dir: Path,
    ) -> None:
        self.hardware_registry = HardwareRegistry()
        self.component_registry = ComponentRegistry()
        self.adapter_registry = AdapterRegistry()
        self.package_manager = PackageManager(
            builtin_dir=builtin_packages_dir,
            user_dir=user_packages_dir,
            hardware_registry=self.hardware_registry,
            component_registry=self.component_registry,
            adapter_registry=self.adapter_registry,
        )
        self.package_manager.reload_all()
        self.build_workspace_dir = build_workspace_dir
        self.serial_monitor = SerialMonitorManager()
        self.build_jobs = BuildJobManager()
        self.imported_pio_dir: Path | None = None
        self.project_file_path: Path | None = None
        self.project: ProjectModel = self._create_initial_project()

    def generate_firmware(self) -> CodegenPreviewResponse:
        snap = self.snapshot()
        ir = build_program_ir(
            self.project,
            snap.board,
            snap.mcu,
            component_registry=self.component_registry,
            adapter_registry=self.adapter_registry,
        )
        codegen = generate_cpp_project(ir)
        return CodegenPreviewResponse(
            valid=snap.validation.valid,
            validation=snap.validation,
            ir=ir,
            codegen=codegen,
        )

    def current_build_dir(self) -> Path:
        slug = "".join(
            ch.lower() if ch.isalnum() else "_" for ch in self.project.metadata.name
        ).strip("_")
        return self.build_workspace_dir / (slug or "esp32_project")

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
        # Pre-configure GPIO2 (onboard LED) and GPIO4 (external LED with 220R resistor in schematic)
        project.set_gpio_config(
            GpioConfig(
                gpio=2,
                alias="LED_ONBOARD",
                mode=GpioMode.DIGITAL_OUT,
                initial_state=InitialState.LOW,
                notes="LED azul onboard da placa DOIT ESP32 DEVKIT V1.",
            )
        )
        project.set_gpio_config(
            GpioConfig(
                gpio=4,
                alias="LED_EXTERNO",
                mode=GpioMode.DIGITAL_OUT,
                initial_state=InitialState.LOW,
                notes="LED externo 5mm protegido por resistor 220Ω no esquema elétrico.",
            )
        )
        if (
            self.component_registry.get_component("generic.led-5mm") is not None
            and self.component_registry.get_component("generic.resistor-220r") is not None
        ):
            project.components = [
                ProjectComponentInstance(
                    id="comp_led1",
                    component_id="generic.led-5mm",
                    name="LED1 (Externo)",
                    gpio_bindings={"anode": 4},
                    notes="LED indicador externo acionado pelo GPIO4.",
                ),
                ProjectComponentInstance(
                    id="comp_r1",
                    component_id="generic.resistor-220r",
                    name="R1 (220Ω)",
                    gpio_bindings={},
                    notes="Limitador de corrente em série com LED1 (~5.9 mA).",
                ),
            ]
            project.schematic = SchematicModel(
                nodes=[
                    SchematicNode(
                        id="sch_board",
                        kind=SchematicNodeKind.BOARD,
                        label=f"{default_board.manufacturer} {default_board.model}",
                        position=NodePosition(x=30, y=50),
                    ),
                    SchematicNode(
                        id="sch_r1",
                        kind=SchematicNodeKind.COMPONENT,
                        label="R1 (220Ω)",
                        component_instance_id="comp_r1",
                        position=NodePosition(x=370, y=130),
                    ),
                    SchematicNode(
                        id="sch_led1",
                        kind=SchematicNodeKind.COMPONENT,
                        label="LED1 (Externo)",
                        component_instance_id="comp_led1",
                        position=NodePosition(x=630, y=120),
                    ),
                    SchematicNode(
                        id="sch_gnd",
                        kind=SchematicNodeKind.GND_RAIL,
                        label="GND (0V)",
                        voltage_v=0.0,
                        position=NodePosition(x=900, y=155),
                    ),
                ],
                wires=[
                    SchematicWire(
                        id="w_gpio4_r1",
                        from_node="sch_board",
                        from_terminal="gpio:4",
                        to_node="sch_r1",
                        to_terminal="t1",
                        wire_kind="signal",
                        net_label="NET_LED_CTRL",
                        physical_verified=False,
                    ),
                    SchematicWire(
                        id="w_r1_led1",
                        from_node="sch_r1",
                        from_terminal="t2",
                        to_node="sch_led1",
                        to_terminal="anode",
                        wire_kind="signal",
                        net_label="NET_LED_ANODE",
                        physical_verified=False,
                    ),
                    SchematicWire(
                        id="w_led1_gnd",
                        from_node="sch_led1",
                        from_terminal="cathode",
                        to_node="sch_gnd",
                        to_terminal="gnd",
                        wire_kind="gnd",
                        net_label="GND",
                        physical_verified=False,
                    ),
                ],
            )
        project.variables = [
            ProjectVariable(
                id="var_interval_ms",
                name="intervalo_ms",
                data_type=DataType.INT,
                initial_value=500,
                is_const=False,
                notes="Intervalo de piscagem do LED onboard em milissegundos.",
            )
        ]
        project.graphs.setup = GraphContainer(
            id="setup",
            name="Setup",
            kind="setup",
            nodes=[
                BlockNode(
                    id="setup_entry",
                    type="entry.setup",
                    position=NodePosition(x=40, y=120),
                ),
                BlockNode(
                    id="setup_serial",
                    type="comm.serial_begin",
                    properties={"baud_rate": "115200"},
                    position=NodePosition(x=280, y=110),
                ),
                BlockNode(
                    id="setup_gpio_ref",
                    type="hardware.gpio_ref",
                    properties={"gpio": 2},
                    position=NodePosition(x=280, y=260),
                ),
                BlockNode(
                    id="setup_pin_cfg",
                    type="gpio.configure",
                    properties={"mode": "digital_out"},
                    position=NodePosition(x=560, y=130),
                ),
                BlockNode(
                    id="setup_print",
                    type="comm.serial_print",
                    properties={"text": "ESP32 DevKit V1 iniciado!", "newline": True},
                    position=NodePosition(x=840, y=130),
                ),
            ],
            edges=[
                GraphEdge(
                    id="e_setup_1",
                    source_node="setup_entry",
                    source_port="exec_out",
                    target_node="setup_serial",
                    target_port="exec_in",
                    kind=PortKind.EXEC,
                ),
                GraphEdge(
                    id="e_setup_2",
                    source_node="setup_serial",
                    source_port="exec_out",
                    target_node="setup_pin_cfg",
                    target_port="exec_in",
                    kind=PortKind.EXEC,
                ),
                GraphEdge(
                    id="e_setup_gpio",
                    source_node="setup_gpio_ref",
                    source_port="gpio",
                    target_node="setup_pin_cfg",
                    target_port="gpio",
                    kind=PortKind.GPIO_REF,
                ),
                GraphEdge(
                    id="e_setup_3",
                    source_node="setup_pin_cfg",
                    source_port="exec_out",
                    target_node="setup_print",
                    target_port="exec_in",
                    kind=PortKind.EXEC,
                ),
            ],
        )
        project.graphs.loop = GraphContainer(
            id="loop",
            name="Loop",
            kind="loop",
            nodes=[
                BlockNode(
                    id="loop_entry",
                    type="entry.loop",
                    position=NodePosition(x=30, y=100),
                ),
                BlockNode(
                    id="loop_led_ref",
                    type="hardware.gpio_ref",
                    properties={"gpio": 2},
                    position=NodePosition(x=30, y=270),
                ),
                BlockNode(
                    id="loop_interval_var",
                    type="data.var_get",
                    properties={"variable_id": "var_interval_ms"},
                    position=NodePosition(x=280, y=290),
                ),
                BlockNode(
                    id="loop_led_on",
                    type="gpio.digital_write",
                    properties={"level": "HIGH"},
                    position=NodePosition(x=260, y=90),
                ),
                BlockNode(
                    id="loop_delay_1",
                    type="time.delay",
                    properties={"ms": 500},
                    position=NodePosition(x=540, y=90),
                ),
                BlockNode(
                    id="loop_led_off",
                    type="gpio.digital_write",
                    properties={"level": "LOW"},
                    position=NodePosition(x=810, y=90),
                ),
                BlockNode(
                    id="loop_delay_2",
                    type="time.delay",
                    properties={"ms": 500},
                    position=NodePosition(x=1090, y=90),
                ),
            ],
            edges=[
                GraphEdge(
                    id="e_loop_1",
                    source_node="loop_entry",
                    source_port="exec_out",
                    target_node="loop_led_on",
                    target_port="exec_in",
                    kind=PortKind.EXEC,
                ),
                GraphEdge(
                    id="e_loop_gpio_1",
                    source_node="loop_led_ref",
                    source_port="gpio",
                    target_node="loop_led_on",
                    target_port="gpio",
                    kind=PortKind.GPIO_REF,
                ),
                GraphEdge(
                    id="e_loop_2",
                    source_node="loop_led_on",
                    source_port="exec_out",
                    target_node="loop_delay_1",
                    target_port="exec_in",
                    kind=PortKind.EXEC,
                ),
                GraphEdge(
                    id="e_loop_data_1",
                    source_node="loop_interval_var",
                    source_port="value",
                    target_node="loop_delay_1",
                    target_port="ms",
                    kind=PortKind.DATA,
                ),
                GraphEdge(
                    id="e_loop_3",
                    source_node="loop_delay_1",
                    source_port="exec_out",
                    target_node="loop_led_off",
                    target_port="exec_in",
                    kind=PortKind.EXEC,
                ),
                GraphEdge(
                    id="e_loop_gpio_2",
                    source_node="loop_led_ref",
                    source_port="gpio",
                    target_node="loop_led_off",
                    target_port="gpio",
                    kind=PortKind.GPIO_REF,
                ),
                GraphEdge(
                    id="e_loop_4",
                    source_node="loop_led_off",
                    source_port="exec_out",
                    target_node="loop_delay_2",
                    target_port="exec_in",
                    kind=PortKind.EXEC,
                ),
                GraphEdge(
                    id="e_loop_data_2",
                    source_node="loop_interval_var",
                    source_port="value",
                    target_node="loop_delay_2",
                    target_port="ms",
                    kind=PortKind.DATA,
                ),
            ],
        )
        return project

    def snapshot(self) -> WorkspaceSnapshot:
        board = self.hardware_registry.get_board(self.project.board.board_id)
        mcu = (
            self.hardware_registry.get_mcu(board.mcu_id)
            if board is not None
            else self.hardware_registry.get_mcu(self.project.board.mcu_id)
        )
        validation = validate_project(
            self.project,
            board,
            mcu,
            component_registry=self.component_registry,
            block_catalog=self.adapter_registry.build_block_catalog(),
        )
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
    build_workspace_dir: Path | None = None,
) -> FastAPI:
    repo_root = resolve_repo_root()
    builtin_dir = builtin_packages_dir or (repo_root / "packages")
    user_dir = user_packages_dir or (repo_root / ".espide_user_packages")
    dist_dir = frontend_dist_dir or (repo_root / "frontend" / "dist")
    build_dir = build_workspace_dir or (repo_root / ".espide_build")

    runtime = IdeRuntime(
        builtin_packages_dir=builtin_dir,
        user_packages_dir=user_dir,
        build_workspace_dir=build_dir,
    )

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

    @app.get("/api/adapters")
    def list_adapters() -> list[dict[str, Any]]:
        return [a.model_dump(mode="json") for a in runtime.adapter_registry.list_adapters()]

    @app.get("/api/packages/{package_id}/export-zip")
    def export_package_zip(package_id: str) -> Response:
        try:
            data = runtime.package_manager.export_package_zip_bytes(package_id)
        except PackageLoadError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return Response(
            content=data,
            media_type="application/zip",
            headers={"Content-Disposition": f'attachment; filename="{package_id}.zip"'},
        )

    @app.post("/api/importers/kicad-sym", response_model=LoadedPackage)
    async def import_kicad_symbol_file(file: UploadFile = File(...)) -> LoadedPackage:
        filename = file.filename or "imported.kicad_sym"
        raw_bytes = await file.read()
        try:
            text = raw_bytes.decode("utf-8", errors="replace")
            return import_kicad_sym_as_package(text, filename, runtime.package_manager)
        except KiCadImportError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except PackageLoadError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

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
        runtime.imported_pio_dir = None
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

    @app.get("/api/blocks/catalog", response_model=list[BlockDefinition])
    def list_block_catalog() -> list[BlockDefinition]:
        return runtime.adapter_registry.build_block_catalog().list_blocks()

    @app.put("/api/project/graphs/{graph_id}", response_model=WorkspaceSnapshot)
    def update_graph(graph_id: str, payload: UpdateGraphRequest) -> WorkspaceSnapshot:
        graph = runtime.project.get_graph(graph_id)
        if graph is None:
            raise HTTPException(status_code=404, detail=f"Grafo '{graph_id}' não encontrado.")
        graph.nodes = payload.nodes
        graph.edges = payload.edges
        return runtime.snapshot()

    @app.post("/api/project/graphs", response_model=WorkspaceSnapshot)
    def create_graph(payload: CreateGraphRequest) -> WorkspaceSnapshot:
        slug = "".join(ch.lower() if ch.isalnum() else "_" for ch in payload.name).strip("_")
        base_id = f"{payload.kind}_{slug or 'novo'}"
        graph_id = base_id
        suffix = 2
        while runtime.project.get_graph(graph_id) is not None:
            graph_id = f"{base_id}_{suffix}"
            suffix += 1
        container = GraphContainer(id=graph_id, name=payload.name.strip(), kind=payload.kind)
        if payload.kind == "event":
            runtime.project.graphs.events.append(container)
        elif payload.kind == "interrupt":
            runtime.project.graphs.interrupts.append(container)
        elif payload.kind == "timer":
            runtime.project.graphs.timers.append(container)
        elif payload.kind == "function":
            runtime.project.graphs.functions.append(container)
        return runtime.snapshot()

    @app.post("/api/project/variables", response_model=WorkspaceSnapshot)
    def create_variable(payload: CreateVariableRequest) -> WorkspaceSnapshot:
        if any(v.name == payload.name for v in runtime.project.variables):
            raise HTTPException(
                status_code=400, detail=f"Já existe uma variável chamada '{payload.name}'."
            )
        var_id = f"var_{payload.name.lower()}"
        suffix = 2
        while runtime.project.get_variable(var_id) is not None:
            var_id = f"var_{payload.name.lower()}_{suffix}"
            suffix += 1
        runtime.project.variables.append(
            ProjectVariable(
                id=var_id,
                name=payload.name,
                data_type=payload.data_type,
                initial_value=payload.initial_value,
                is_const=payload.is_const,
                notes=payload.notes,
            )
        )
        return runtime.snapshot()

    @app.put("/api/project/variables/{variable_id}", response_model=WorkspaceSnapshot)
    def update_variable(variable_id: str, payload: UpdateVariableRequest) -> WorkspaceSnapshot:
        var = runtime.project.get_variable(variable_id)
        if var is None:
            raise HTTPException(status_code=404, detail=f"Variável '{variable_id}' não encontrada.")
        updates = payload.model_dump(exclude_unset=True)
        if "name" in updates and updates["name"] != var.name:
            if any(v.name == updates["name"] for v in runtime.project.variables):
                raise HTTPException(
                    status_code=400, detail=f"Já existe uma variável chamada '{updates['name']}'."
                )
        updated = var.model_copy(update=updates)
        idx = next(i for i, v in enumerate(runtime.project.variables) if v.id == variable_id)
        runtime.project.variables[idx] = updated
        return runtime.snapshot()

    @app.delete("/api/project/variables/{variable_id}", response_model=WorkspaceSnapshot)
    def delete_variable(variable_id: str) -> WorkspaceSnapshot:
        before = len(runtime.project.variables)
        runtime.project.variables = [v for v in runtime.project.variables if v.id != variable_id]
        if len(runtime.project.variables) == before:
            raise HTTPException(status_code=404, detail=f"Variável '{variable_id}' não encontrada.")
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

    @app.post("/api/system/pick-folder")
    def pick_folder() -> dict[str, Any]:
        """Open a native OS folder selection dialog so users can browse to existing ESP projects."""
        try:
            import tkinter as tk
            from tkinter import filedialog

            root = tk.Tk()
            root.withdraw()
            root.attributes("-topmost", True)
            selected = filedialog.askdirectory(title="Selecione a pasta do projeto ESP (PlatformIO / Arduino)")
            root.destroy()
            return {"path": selected or None}
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(
                status_code=501,
                detail=f"Seletor nativo indisponível ({exc}). Cole o caminho da pasta manualmente.",
            ) from exc

    @app.post("/api/project/import-esp", response_model=ImportEspResponse)
    def import_esp_from_path(payload: ImportEspPathRequest) -> ImportEspResponse:
        try:
            proj, report = import_existing_esp_project(
                Path(payload.path),
                runtime.hardware_registry,
                prefer_espide_json=payload.prefer_espide_json,
            )
        except EspProjectImportError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        runtime.project = proj
        src_path = Path(payload.path).resolve()
        pio_dir = src_path if src_path.is_dir() else src_path.parent
        # If imported from a multi-file PlatformIO project (extra .cpp/.h modules), remember its directory for compilation
        has_extra_modules = (
            (pio_dir / "platformio.ini").is_file()
            and (pio_dir / "src").is_dir()
            and len(list((pio_dir / "src").glob("*.cpp"))) > 1
        )
        runtime.imported_pio_dir = pio_dir if has_extra_modules else None
        runtime.project_file_path = (
            Path(report.source_path) if report.source_format == "espide_json" else None
        )
        return ImportEspResponse(workspace=runtime.snapshot(), report=report)

    @app.post("/api/project/import-esp-upload", response_model=ImportEspResponse)
    async def import_esp_upload(file: UploadFile = File(...)) -> ImportEspResponse:
        filename = file.filename or "sketch.ino"
        data = await file.read()
        with tempfile.TemporaryDirectory() as tmp:
            temp_path = Path(tmp) / filename
            temp_path.write_bytes(data)
            try:
                proj, report = import_existing_esp_project(
                    temp_path,
                    runtime.hardware_registry,
                    prefer_espide_json=True,
                )
            except EspProjectImportError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            report.source_path = filename
        runtime.project = proj
        runtime.project_file_path = None
        return ImportEspResponse(workspace=runtime.snapshot(), report=report)

    @app.post("/api/project/export-esp-folder")
    def export_esp_folder(payload: ExportEspFolderRequest) -> dict[str, Any]:
        preview = runtime.generate_firmware()
        target_dir = materialize_codegen_to_dir(preview.codegen, Path(payload.path))
        espide_path: str | None = None
        if payload.include_espide_json:
            slug = "".join(
                ch.lower() if ch.isalnum() else "-" for ch in runtime.project.metadata.name
            ).strip("-")
            saved = save_project_file(
                runtime.project, target_dir / f"{slug or 'projeto'}.espide.json"
            )
            espide_path = str(saved)
            runtime.project_file_path = saved
        return {
            "exported_dir": str(target_dir),
            "files": [f.path for f in preview.codegen.files],
            "espide_json_path": espide_path,
            "valid": preview.valid,
        }

    # --- Phase 3: IR/AST, C++ Codegen, PlatformIO Build & Serial Monitor ---

    @app.get("/api/codegen/generate", response_model=CodegenPreviewResponse)
    def generate_code() -> CodegenPreviewResponse:
        return runtime.generate_firmware()

    @app.get("/api/codegen/export-zip")
    def export_codegen_zip() -> Response:
        preview = runtime.generate_firmware()
        zip_bytes = export_platformio_zip_bytes(preview.codegen)
        slug = "".join(
            ch.lower() if ch.isalnum() else "-" for ch in runtime.project.metadata.name
        ).strip("-")
        filename = f"{slug or 'esp32-firmware'}-platformio.zip"
        return Response(
            content=zip_bytes,
            media_type="application/zip",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )

    @app.get("/api/build/status", response_model=BuildEnvironmentResponse)
    def build_status() -> BuildEnvironmentResponse:
        return BuildEnvironmentResponse(
            platformio=detect_platformio(),
            ports=list_serial_ports(),
        )

    @app.get("/api/build/job", response_model=BuildJobStatus)
    def get_build_job() -> BuildJobStatus:
        return runtime.build_jobs.status()

    @app.post("/api/build/cancel", response_model=BuildJobStatus)
    def cancel_build_job() -> BuildJobStatus:
        return runtime.build_jobs.cancel()

    @app.post("/api/build/start", response_model=BuildJobStatus)
    def start_build_job(payload: StartBuildJobRequest | None = None) -> BuildJobStatus:
        req = payload or StartBuildJobRequest()
        preview = runtime.generate_firmware()
        if not preview.valid and not req.force:
            err_details = [
                f"  - [{d.code}] {d.message}"
                for d in preview.validation.diagnostics
                if d.severity.value == "error"
            ]
            return runtime.build_jobs.fail_immediately(
                action=req.action,
                status="blocked",
                stage=f"Bloqueado por {preview.validation.error_count} erro(s) de validação",
                error_summary=(
                    f"{'Upload' if req.action == 'upload' else 'Compilação'} bloqueado(a): "
                    f"corrija os {preview.validation.error_count} erro(s) de hardware/blocos no painel Diagnósticos."
                ),
                build_dir=str(runtime.imported_pio_dir or runtime.current_build_dir()),
                exit_code=2,
                extra_lines=err_details,
            )

        if req.action == "upload" and runtime.serial_monitor.status().connected:
            runtime.serial_monitor.disconnect()

        return runtime.build_jobs.start(
            codegen_result=preview.codegen,
            build_dir=runtime.current_build_dir(),
            action=req.action,
            upload_port=req.port,
            existing_project_dir=runtime.imported_pio_dir,
        )

    @app.post("/api/build/compile", response_model=BuildResult)
    def build_compile(payload: BuildActionRequest | None = None) -> BuildResult:
        req = payload or BuildActionRequest()
        preview = runtime.generate_firmware()
        if not preview.valid and not req.force:
            return BuildResult(
                action="compile",
                success=False,
                exit_code=2,
                build_dir=str(runtime.current_build_dir()),
                stderr=(
                    f"Compilação bloqueada: o projeto possui {preview.validation.error_count} erro(s) "
                    "de validação de hardware/blocos. Corrija-os no painel de Diagnósticos antes de compilar."
                ),
            )
        return run_platformio_action(
            codegen_result=preview.codegen,
            build_dir=runtime.current_build_dir(),
            action="compile",
        )

    @app.post("/api/build/upload", response_model=BuildResult)
    def build_upload(payload: BuildActionRequest | None = None) -> BuildResult:
        req = payload or BuildActionRequest()
        preview = runtime.generate_firmware()
        if not preview.valid and not req.force:
            return BuildResult(
                action="upload",
                success=False,
                exit_code=2,
                build_dir=str(runtime.current_build_dir()),
                stderr=(
                    f"Upload bloqueado: o projeto possui {preview.validation.error_count} erro(s) "
                    "de validação de hardware/blocos."
                ),
            )
        # Release serial monitor if currently holding the port
        if runtime.serial_monitor.status().connected:
            runtime.serial_monitor.disconnect()
        return run_platformio_action(
            codegen_result=preview.codegen,
            build_dir=runtime.current_build_dir(),
            action="upload",
            upload_port=req.port,
        )

    @app.get("/api/serial/status", response_model=SerialStatus)
    def serial_status() -> SerialStatus:
        return runtime.serial_monitor.status()

    @app.post("/api/serial/connect", response_model=SerialStatus)
    def serial_connect(payload: SerialConnectRequest) -> SerialStatus:
        return runtime.serial_monitor.connect(payload.port, payload.baud_rate)

    @app.post("/api/serial/disconnect", response_model=SerialStatus)
    def serial_disconnect() -> SerialStatus:
        return runtime.serial_monitor.disconnect()

    @app.post("/api/serial/send", response_model=SerialStatus)
    def serial_send(payload: SerialSendRequest) -> SerialStatus:
        return runtime.serial_monitor.send(payload.text)

    @app.post("/api/serial/clear", response_model=SerialStatus)
    def serial_clear() -> SerialStatus:
        return runtime.serial_monitor.clear()

    # --- Phase 4: Components & Integrated Electrical Schematic ---

    @app.post("/api/project/components", response_model=WorkspaceSnapshot)
    def add_component(payload: AddComponentRequest) -> WorkspaceSnapshot:
        cdef = runtime.component_registry.get_component(payload.component_id)
        if cdef is None:
            raise HTTPException(
                status_code=404,
                detail=f"Componente '{payload.component_id}' não encontrado nos pacotes carregados.",
            )
        base_slug = "".join(ch.lower() if ch.isalnum() else "_" for ch in cdef.category).strip("_")
        idx = len(runtime.project.components) + 1
        inst_id = f"comp_{base_slug}_{idx}"
        while runtime.project.get_component_instance(inst_id) is not None:
            idx += 1
            inst_id = f"comp_{base_slug}_{idx}"

        display_name = (payload.name or f"{cdef.name} #{idx}").strip()
        inst = ProjectComponentInstance(
            id=inst_id,
            component_id=cdef.id,
            name=display_name,
            gpio_bindings=payload.gpio_bindings,
            notes=payload.notes,
        )
        runtime.project.components.append(inst)

        if payload.add_to_schematic:
            offset = len(runtime.project.schematic.nodes) * 32
            runtime.project.schematic.nodes.append(
                SchematicNode(
                    id=f"sch_{inst_id}",
                    kind=SchematicNodeKind.COMPONENT,
                    label=display_name,
                    component_instance_id=inst_id,
                    position=NodePosition(x=360 + (offset % 320), y=90 + (offset % 240)),
                )
            )
        return runtime.snapshot()

    @app.put("/api/project/components/{instance_id}", response_model=WorkspaceSnapshot)
    def update_component(instance_id: str, payload: UpdateComponentRequest) -> WorkspaceSnapshot:
        inst = runtime.project.get_component_instance(instance_id)
        if inst is None:
            raise HTTPException(status_code=404, detail=f"Componente '{instance_id}' não encontrado.")
        updates = payload.model_dump(exclude_unset=True)
        updated = inst.model_copy(update=updates)
        idx = next(i for i, c in enumerate(runtime.project.components) if c.id == instance_id)
        runtime.project.components[idx] = updated
        if "name" in updates and updates["name"]:
            for snode in runtime.project.schematic.nodes:
                if snode.component_instance_id == instance_id:
                    snode.label = updates["name"]
        return runtime.snapshot()

    @app.delete("/api/project/components/{instance_id}", response_model=WorkspaceSnapshot)
    def delete_component(instance_id: str) -> WorkspaceSnapshot:
        before = len(runtime.project.components)
        runtime.project.components = [
            c for c in runtime.project.components if c.id != instance_id
        ]
        if len(runtime.project.components) == before:
            raise HTTPException(status_code=404, detail=f"Componente '{instance_id}' não encontrado.")
        removed_snode_ids = {
            n.id for n in runtime.project.schematic.nodes if n.component_instance_id == instance_id
        }
        runtime.project.schematic.nodes = [
            n for n in runtime.project.schematic.nodes if n.id not in removed_snode_ids
        ]
        runtime.project.schematic.wires = [
            w
            for w in runtime.project.schematic.wires
            if w.from_node not in removed_snode_ids and w.to_node not in removed_snode_ids
        ]
        return runtime.snapshot()

    @app.put("/api/project/schematic", response_model=WorkspaceSnapshot)
    def update_schematic(payload: UpdateSchematicRequest) -> WorkspaceSnapshot:
        runtime.project.schematic = SchematicModel(nodes=payload.nodes, wires=payload.wires)
        return runtime.snapshot()

    @app.patch("/api/project/schematic/wires/{wire_id}", response_model=WorkspaceSnapshot)
    def update_schematic_wire(wire_id: str, payload: UpdateWireRequest) -> WorkspaceSnapshot:
        updates = payload.model_dump(exclude_unset=True)
        for i, w in enumerate(runtime.project.schematic.wires):
            if w.id == wire_id:
                runtime.project.schematic.wires[i] = w.model_copy(update=updates)
                return runtime.snapshot()
        raise HTTPException(status_code=404, detail=f"Fio '{wire_id}' não encontrado no esquema.")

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
