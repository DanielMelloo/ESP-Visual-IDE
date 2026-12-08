"""Import existing PlatformIO or Arduino (.ino/.cpp) ESP projects into ESP Visual IDE."""

from __future__ import annotations

import configparser
import re
import shutil
import tempfile
import zipfile
from pathlib import Path
from pydantic import BaseModel, Field

from esp_ide.blocks.models import (
    BlockNode,
    DataType,
    GraphEdge,
    NodePosition,
    PortKind,
    ProjectVariable,
)
from esp_ide.hardware.models import BoardDefinition, McuDefinition
from esp_ide.hardware.registry import HardwareRegistry
from esp_ide.project.models import (
    GpioConfig,
    GpioMode,
    GraphContainer,
    InitialState,
    ProjectModel,
    PullMode,
)
from esp_ide.project.store import create_project_for_board, load_project_file


class EspProjectImportError(Exception):
    """Raised when an existing ESP project folder or archive cannot be imported."""


class EspImportReport(BaseModel):
    source_path: str
    source_format: str = Field(..., description="platformio, arduino, cpp, or espide_json")
    project_name: str
    detected_board_id: str
    detected_mcu_id: str
    detected_framework: str = "arduino"
    detected_pins: list[int] = Field(default_factory=list)
    detected_variables: list[str] = Field(default_factory=list)
    setup_blocks_count: int = 0
    loop_blocks_count: int = 0
    unmapped_lines: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


# Common PlatformIO board aliases mapped to built-in board IDs
BOARD_ALIASES: dict[str, str] = {
    "esp32doit-devkit-v1": "doit.esp32-devkit-v1-30pin",
    "esp32dev": "doit.esp32-devkit-v1-30pin",
    "esp32-s3-devkitc-1": "espressif.esp32-s3-devkitc-1",
    "nodemcuv2": "nodemcu.esp8266-v2-30pin",
    "nodemcu": "nodemcu.esp8266-v2-30pin",
    "esp12e": "nodemcu.esp8266-v2-30pin",
    "d1_mini": "nodemcu.esp8266-v2-30pin",
}

NODEMCU_PIN_MAP: dict[str, int] = {
    "D0": 16,
    "D1": 5,
    "D2": 4,
    "D3": 0,
    "D4": 2,
    "D5": 14,
    "D6": 12,
    "D7": 13,
    "D8": 15,
    "A0": 17,
}


def _strip_comments(code: str) -> str:
    """Remove C/C++ /* ... */ and // ... comments while preserving string literals."""
    pattern = re.compile(
        r'("(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\')|(/\*[\s\S]*?\*/|//[^\n]*)'
    )
    return pattern.sub(lambda m: m.group(1) if m.group(1) is not None else "", code)


def _extract_function_body(code: str, fn_name: str) -> str | None:
    """Extract the balanced { ... } body of 'void <fn_name>()'."""
    match = re.search(rf"\bvoid\s+{re.escape(fn_name)}\s*\([^)]*\)\s*\{{", code)
    if not match:
        return None
    start = match.end()
    depth = 1
    i = start
    in_str = False
    str_ch = ""
    while i < len(code) and depth > 0:
        ch = code[i]
        if in_str:
            if ch == "\\" and i + 1 < len(code):
                i += 2
                continue
            if ch == str_ch:
                in_str = False
        else:
            if ch in ('"', "'"):
                in_str = True
                str_ch = ch
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    return code[start:i]
        i += 1
    return None


def _split_top_level_statements(body: str) -> list[str]:
    """Split a C++ function body into top-level ';' statements (skipping nested blocks cleanly)."""
    stmts: list[str] = []
    buf: list[str] = []
    depth = 0
    in_str = False
    str_ch = ""
    i = 0
    while i < len(body):
        ch = body[i]
        if in_str:
            buf.append(ch)
            if ch == "\\" and i + 1 < len(body):
                buf.append(body[i + 1])
                i += 2
                continue
            if ch == str_ch:
                in_str = False
        else:
            if ch in ('"', "'"):
                in_str = True
                str_ch = ch
                buf.append(ch)
            elif ch == "{":
                depth += 1
                buf.append(ch)
            elif ch == "}":
                depth = max(0, depth - 1)
                buf.append(ch)
                if depth == 0:
                    text = "".join(buf).strip()
                    if text:
                        stmts.append(text)
                    buf = []
            elif ch == ";" and depth == 0:
                text = "".join(buf).strip()
                if text:
                    stmts.append(text)
                buf = []
            else:
                buf.append(ch)
        i += 1
    tail = "".join(buf).strip()
    if tail:
        stmts.append(tail)
    return stmts


def _resolve_board(
    pio_board: str | None,
    pio_platform: str | None,
    registry: HardwareRegistry,
    warnings: list[str],
) -> tuple[BoardDefinition, McuDefinition, str]:
    boards = registry.list_boards()
    if not boards:
        raise EspProjectImportError("Nenhuma placa carregada no HardwareRegistry.")

    if pio_board:
        target = pio_board.strip().lower()
        # 1. Exact match against registered board frameworks
        for board in boards:
            for fw in board.frameworks:
                if fw.platformio_board.lower() == target:
                    mcu = registry.get_mcu(board.mcu_id)
                    if mcu is not None:
                        pkg = registry.package_for_board(board.id) or "unknown"
                        return board, mcu, pkg
        # 2. Known alias map
        alias_id = BOARD_ALIASES.get(target)
        if alias_id:
            pair = registry.get_board_with_mcu(alias_id)
            if pair:
                board, mcu = pair
                return board, mcu, registry.package_for_board(board.id) or "unknown"
        warnings.append(
            f"Placa PlatformIO '{pio_board}' não encontrada nos pacotes instalados; "
            "usando placa compatível mais próxima."
        )

    # 3. Fallback by platform family
    if pio_platform and "8266" in pio_platform.lower():
        pair = registry.get_board_with_mcu("nodemcu.esp8266-v2-30pin")
        if pair:
            return pair[0], pair[1], registry.package_for_board(pair[0].id) or "unknown"

    default_pair = registry.get_board_with_mcu("doit.esp32-devkit-v1-30pin")
    if default_pair:
        return default_pair[0], default_pair[1], registry.package_for_board(default_pair[0].id) or "unknown"

    first = boards[0]
    mcu = registry.get_mcu(first.mcu_id)
    if mcu is None:
        raise EspProjectImportError(f"MCU '{first.mcu_id}' não encontrado.")
    return first, mcu, registry.package_for_board(first.id) or "unknown"


def _parse_platformio_ini(ini_path: Path) -> dict[str, object]:
    parser = configparser.ConfigParser(interpolation=None)
    parser.read(ini_path, encoding="utf-8")
    result: dict[str, object] = {
        "board": None,
        "platform": None,
        "framework": "arduino",
        "lib_deps": [],
    }
    for section in parser.sections():
        if section.startswith("env:"):
            sec = parser[section]
            result["board"] = sec.get("board", fallback=None)
            result["platform"] = sec.get("platform", fallback=None)
            result["framework"] = sec.get("framework", fallback="arduino")
            raw_deps = sec.get("lib_deps", fallback="")
            deps = [
                line.strip()
                for line in raw_deps.splitlines()
                if line.strip() and not line.strip().startswith(";")
            ]
            result["lib_deps"] = deps
            break
    return result


def _parse_pin_expr(
    raw: str, pin_symbols: dict[str, int], mcu_family: str
) -> int | None:
    tok = raw.strip()
    if tok.isdigit():
        return int(tok)
    if tok in pin_symbols:
        return pin_symbols[tok]
    if tok.upper() == "LED_BUILTIN":
        return 2
    if mcu_family.upper() == "ESP8266" and tok.upper() in NODEMCU_PIN_MAP:
        return NODEMCU_PIN_MAP[tok.upper()]
    m_gpio = re.match(r"^GPIO_NUM_(\d+)$", tok)
    if m_gpio:
        return int(m_gpio.group(1))
    return None


def _parse_string_literal(raw: str) -> str | None:
    s = raw.strip()
    if len(s) >= 2 and s[0] == '"' and s[-1] == '"':
        return s[1:-1].replace('\\"', '"')
    return None


def import_existing_esp_project(
    source_path: Path,
    hardware_registry: HardwareRegistry,
    prefer_espide_json: bool = True,
) -> tuple[ProjectModel, EspImportReport]:
    """Open an existing PlatformIO folder, Arduino sketch folder, .ino/.cpp file, or .zip archive."""
    src = source_path.resolve()
    if not src.exists():
        raise EspProjectImportError(f"Caminho não encontrado: '{src}'.")

    # Handle .zip archives via temporary extraction
    if src.is_file() and src.suffix.lower() == ".zip":
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            with zipfile.ZipFile(src, "r") as zf:
                for member in zf.infolist():
                    target = (tmp_dir / member.filename).resolve()
                    try:
                        target.relative_to(tmp_dir.resolve())
                    except ValueError as exc:
                        raise EspProjectImportError(f"Entrada zip insegura: '{member.filename}'.") from exc
                zf.extractall(tmp_dir)
            # Descend into single wrapper directory if present
            entries = [p for p in tmp_dir.iterdir() if not p.name.startswith("__MACOSX")]
            root = entries[0] if len(entries) == 1 and entries[0].is_dir() else tmp_dir
            proj, rep = import_existing_esp_project(
                root, hardware_registry, prefer_espide_json=prefer_espide_json
            )
            rep.source_path = str(src)
            return proj, rep

    # Direct .espide.json file
    if src.is_file() and src.name.endswith(".espide.json"):
        proj = load_project_file(src)
        return proj, EspImportReport(
            source_path=str(src),
            source_format="espide_json",
            project_name=proj.metadata.name,
            detected_board_id=proj.board.board_id,
            detected_mcu_id=proj.board.mcu_id,
            detected_framework=proj.board.framework,
            detected_pins=[int(k) for k, v in proj.gpios.items() if v.mode != GpioMode.UNASSIGNED],
            detected_variables=[v.name for v in proj.variables],
            setup_blocks_count=len(proj.graphs.setup.nodes),
            loop_blocks_count=len(proj.graphs.loop.nodes),
        )

    warnings: list[str] = []
    source_format = "cpp"
    pio_meta: dict[str, object] = {
        "board": None,
        "platform": None,
        "framework": "arduino",
        "lib_deps": [],
    }

    if src.is_dir():
        # Optional native .espide.json inside folder
        if prefer_espide_json:
            native = sorted(src.glob("*.espide.json"))
            if native:
                proj = load_project_file(native[0])
                return proj, EspImportReport(
                    source_path=str(native[0]),
                    source_format="espide_json",
                    project_name=proj.metadata.name,
                    detected_board_id=proj.board.board_id,
                    detected_mcu_id=proj.board.mcu_id,
                    detected_framework=proj.board.framework,
                    detected_pins=[
                        int(k) for k, v in proj.gpios.items() if v.mode != GpioMode.UNASSIGNED
                    ],
                    detected_variables=[v.name for v in proj.variables],
                    setup_blocks_count=len(proj.graphs.setup.nodes),
                    loop_blocks_count=len(proj.graphs.loop.nodes),
                )

        project_name = src.name
        ini_path = src / "platformio.ini"
        if ini_path.is_file():
            source_format = "platformio"
            pio_meta = _parse_platformio_ini(ini_path)

        # Collect header & source files
        header_files: list[Path] = []
        source_files: list[Path] = []
        if (src / "include").is_dir():
            header_files.extend(sorted((src / "include").glob("*.h")))
        header_files.extend(sorted(src.glob("*.h")))
        if (src / "src").is_dir():
            main_cpp = src / "src" / "main.cpp"
            if main_cpp.is_file():
                source_files.append(main_cpp)
            for p in sorted((src / "src").glob("*.cpp")) + sorted((src / "src").glob("*.ino")):
                if p not in source_files:
                    source_files.append(p)
        ino_root = sorted(src.glob("*.ino"))
        if ino_root and source_format != "platformio":
            source_format = "arduino"
        source_files.extend(p for p in ino_root if p not in source_files)
        if not source_files:
            source_files.extend(sorted(src.glob("*.cpp")))
        if not source_files:
            raise EspProjectImportError(
                f"Nenhum arquivo .cpp ou .ino encontrado em '{src}'."
            )
    else:
        # Single .ino / .cpp / platformio.ini file
        if src.name.lower() == "platformio.ini":
            return import_existing_esp_project(
                src.parent, hardware_registry, prefer_espide_json=prefer_espide_json
            )
        if src.suffix.lower() not in {".ino", ".cpp", ".c"}:
            raise EspProjectImportError(
                "Informe uma pasta de projeto PlatformIO/Arduino, arquivo .ino/.cpp ou .zip."
            )
        source_format = "arduino" if src.suffix.lower() == ".ino" else "cpp"
        project_name = src.stem
        header_files = sorted(src.parent.glob("*.h"))
        source_files = [src]

    board, mcu, pkg_id = _resolve_board(
        pio_meta["board"] if isinstance(pio_meta["board"], str) else None,
        pio_meta["platform"] if isinstance(pio_meta["platform"], str) else None,
        hardware_registry,
        warnings,
    )
    framework = str(pio_meta.get("framework") or "arduino")

    project = create_project_for_board(
        name=project_name,
        board=board,
        mcu=mcu,
        package_id=pkg_id,
        framework=framework,
        description=f"Projeto ESP importado de '{src.name}' ({source_format}).",
    )
    project.modules = list(pio_meta.get("lib_deps", []))  # type: ignore[arg-type]

    # Combine headers + primary source for static analysis
    headers_text = "\n".join(
        _strip_comments(p.read_text(encoding="utf-8", errors="replace")) for p in header_files
    )
    primary_code = _strip_comments(
        "\n".join(p.read_text(encoding="utf-8", errors="replace") for p in source_files)
    )
    full_code = f"{headers_text}\n{primary_code}"

    # Detect Wi-Fi / Bluetooth features
    if re.search(r"#include\s*<(?:WiFi|ESP8266WiFi)\.h>|\bWiFi\.begin\s*\(", full_code):
        project.features.wifi_enabled = True
    if re.search(r"#include\s*<(?:BluetoothSerial|BLEDevice)\.h>", full_code):
        project.features.bluetooth_enabled = True

    # 1. Extract pin constants (#define PIN_X 4 or constexpr/const uint8_t/int PIN_X = 4;)
    pin_symbols: dict[str, int] = {}
    for m in re.finditer(r"#define\s+([A-Za-z_][A-Za-z0-9_]*)\s+(\d+)\b", full_code):
        sym, num = m.group(1), int(m.group(2))
        if mcu.get_gpio(num) is not None and (
            "PIN" in sym.upper() or "LED" in sym.upper() or "GPIO" in sym.upper() or "BTN" in sym.upper() or "RELAY" in sym.upper() or "DHT" in sym.upper() or "SENSOR" in sym.upper()
        ):
            pin_symbols[sym] = num

    for m in re.finditer(
        r"\b(?:constexpr|const)\s+(?:uint8_t|int|int8_t|byte)\s+([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(\d+)\s*;",
        full_code,
    ):
        sym, num = m.group(1), int(m.group(2))
        if mcu.get_gpio(num) is not None:
            pin_symbols[sym] = num

    # Apply discovered pin aliases to project GPIOs
    for sym, gnum in pin_symbols.items():
        clean_alias = re.sub(r"^PIN_", "", sym, flags=re.IGNORECASE)
        cfg = project.get_gpio_config(gnum) or GpioConfig(gpio=gnum)
        if not cfg.alias:
            cfg.alias = clean_alias
            project.set_gpio_config(cfg)

    # 2. Extract DHT instances: DHT dht_4(PIN_DHT, DHT22);
    dht_objects: dict[str, tuple[int, str]] = {}
    for m in re.finditer(
        r"\bDHT\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(\s*([^,]+?)\s*,\s*(DHT11|DHT22)\s*\)\s*;",
        full_code,
    ):
        obj_name, pin_raw, sensor_type = m.group(1), m.group(2), m.group(3)
        gnum = _parse_pin_expr(pin_raw, pin_symbols, mcu.family)
        if gnum is not None:
            dht_objects[obj_name] = (gnum, sensor_type)
            cfg = project.get_gpio_config(gnum) or GpioConfig(gpio=gnum)
            if cfg.mode == GpioMode.UNASSIGNED:
                cfg.mode = GpioMode.DIGITAL_IN
                project.set_gpio_config(cfg)

    # 3. Extract global typed variables (excluding setup/loop bodies and pin constants)
    setup_body = _extract_function_body(primary_code, "setup") or ""
    loop_body = _extract_function_body(primary_code, "loop") or ""
    global_region = primary_code
    if setup_body:
        global_region = global_region.replace(setup_body, "")
    if loop_body:
        global_region = global_region.replace(loop_body, "")

    var_by_name: dict[str, ProjectVariable] = {}
    var_re = re.compile(
        r"^\s*(?:(const|constexpr)\s+)?(int32_t|int|long|float|double|bool|String)\s+([A-Za-z_][A-Za-z0-9_]*)\s*=\s*([^;]+);",
        re.MULTILINE,
    )
    for m in var_re.finditer(global_region):
        qual, ctype, vname, raw_val = m.group(1), m.group(2), m.group(3), m.group(4).strip()
        if vname in pin_symbols:
            continue
        is_const = qual is not None
        if ctype in {"int32_t", "int", "long"}:
            dtype = DataType.INT
            try:
                val: object = int(raw_val)
            except ValueError:
                val = 0
        elif ctype in {"float", "double"}:
            dtype = DataType.FLOAT
            try:
                val = float(raw_val.rstrip("fF"))
            except ValueError:
                val = 0.0
        elif ctype == "bool":
            dtype = DataType.BOOL
            val = raw_val.lower() == "true"
        else:
            dtype = DataType.STRING
            val = _parse_string_literal(raw_val) or raw_val

        pvar = ProjectVariable(
            id=f"var_{vname.lower()}",
            name=vname,
            data_type=dtype,
            initial_value=val,
            is_const=is_const,
        )
        var_by_name[vname] = pvar
        project.variables.append(pvar)

    # 4. Reconstruct Setup & Loop graphs
    unmapped_lines: list[str] = []
    detected_pins: set[int] = set(pin_symbols.values())

    def _ensure_gpio_mode(gnum: int, mode: GpioMode, pull: PullMode = PullMode.NONE) -> None:
        detected_pins.add(gnum)
        cfg = project.get_gpio_config(gnum) or GpioConfig(gpio=gnum)
        if cfg.mode == GpioMode.UNASSIGNED or mode != GpioMode.UNASSIGNED:
            cfg.mode = mode
        if pull != PullMode.NONE:
            cfg.pull = pull
        project.set_gpio_config(cfg)

    def _reconstruct_graph(graph_id: str, name: str, kind: str, body: str) -> GraphContainer:
        entry_id = f"{graph_id}_entry"
        nodes: list[BlockNode] = [
            BlockNode(id=entry_id, type=f"entry.{kind}", position=NodePosition(x=40, y=120))
        ]
        edges: list[GraphEdge] = []
        gpio_ref_nodes: dict[int, str] = {}
        prev_exec_id = entry_id
        step_idx = 0

        def get_or_create_gpio_ref(gnum: int) -> str:
            if gnum not in gpio_ref_nodes:
                ref_id = f"{graph_id}_gpio_{gnum}"
                idx = len(gpio_ref_nodes)
                nodes.append(
                    BlockNode(
                        id=ref_id,
                        type="hardware.gpio_ref",
                        properties={"gpio": gnum},
                        position=NodePosition(x=40 + idx * 230, y=310),
                    )
                )
                gpio_ref_nodes[gnum] = ref_id
            return gpio_ref_nodes[gnum]

        def add_exec_block(
            blk_type: str,
            props: dict[str, object],
            gpio_for_ref: int | None = None,
        ) -> str:
            nonlocal prev_exec_id, step_idx
            step_idx += 1
            nid = f"{graph_id}_b{step_idx}"
            nodes.append(
                BlockNode(
                    id=nid,
                    type=blk_type,
                    properties=props,
                    position=NodePosition(x=40 + step_idx * 270, y=110),
                )
            )
            edges.append(
                GraphEdge(
                    id=f"e_{graph_id}_{step_idx}",
                    source_node=prev_exec_id,
                    source_port="exec_out",
                    target_node=nid,
                    target_port="exec_in",
                    kind=PortKind.EXEC,
                )
            )
            if gpio_for_ref is not None:
                ref_id = get_or_create_gpio_ref(gpio_for_ref)
                edges.append(
                    GraphEdge(
                        id=f"eg_{graph_id}_{step_idx}",
                        source_node=ref_id,
                        source_port="gpio",
                        target_node=nid,
                        target_port="gpio",
                        kind=PortKind.GPIO_REF,
                    )
                )
            prev_exec_id = nid
            return nid

        def attach_expr_node(expr_raw: str, target_node: str, target_port: str) -> bool:
            expr = expr_raw.strip()
            # Variable reference
            if expr in var_by_name:
                vid = f"{graph_id}_expr_{len(nodes) + 1}"
                nodes.append(
                    BlockNode(
                        id=vid,
                        type="data.var_get",
                        properties={"variable_id": var_by_name[expr].id},
                        position=NodePosition(x=40 + step_idx * 270, y=240),
                    )
                )
                edges.append(
                    GraphEdge(
                        id=f"ed_{graph_id}_{len(edges) + 1}",
                        source_node=vid,
                        source_port="value",
                        target_node=target_node,
                        target_port=target_port,
                        kind=PortKind.DATA,
                    )
                )
                return True
            # analogRead(pin)
            m_ar = re.match(r"^analogRead\s*\(\s*([^)]+)\s*\)$", expr)
            if m_ar:
                g = _parse_pin_expr(m_ar.group(1), pin_symbols, mcu.family)
                if g is not None:
                    _ensure_gpio_mode(g, GpioMode.ADC)
                    nid = f"{graph_id}_expr_{len(nodes) + 1}"
                    nodes.append(
                        BlockNode(
                            id=nid,
                            type="gpio.analog_read",
                            properties={"gpio": g},
                            position=NodePosition(x=40 + step_idx * 270, y=240),
                        )
                    )
                    edges.append(
                        GraphEdge(
                            id=f"ed_{graph_id}_{len(edges) + 1}",
                            source_node=nid,
                            source_port="value",
                            target_node=target_node,
                            target_port=target_port,
                            kind=PortKind.DATA,
                        )
                    )
                    return True
            # digitalRead(pin)
            m_dr = re.match(r"^digitalRead\s*\(\s*([^)]+)\s*\)$", expr)
            if m_dr:
                g = _parse_pin_expr(m_dr.group(1), pin_symbols, mcu.family)
                if g is not None:
                    _ensure_gpio_mode(g, GpioMode.DIGITAL_IN)
                    nid = f"{graph_id}_expr_{len(nodes) + 1}"
                    nodes.append(
                        BlockNode(
                            id=nid,
                            type="gpio.digital_read",
                            properties={"gpio": g},
                            position=NodePosition(x=40 + step_idx * 270, y=240),
                        )
                    )
                    edges.append(
                        GraphEdge(
                            id=f"ed_{graph_id}_{len(edges) + 1}",
                            source_node=nid,
                            source_port="value",
                            target_node=target_node,
                            target_port=target_port,
                            kind=PortKind.DATA,
                        )
                    )
                    return True
            # dht.readTemperature() / readHumidity()
            m_dht = re.match(r"^([A-Za-z_][A-Za-z0-9_]*)\.(readTemperature|readHumidity)\s*\(\s*\)$", expr)
            if m_dht and m_dht.group(1) in dht_objects:
                g, stype = dht_objects[m_dht.group(1)]
                is_temp = m_dht.group(2) == "readTemperature"
                nid = f"{graph_id}_expr_{len(nodes) + 1}"
                nodes.append(
                    BlockNode(
                        id=nid,
                        type="module.dht.read_temp" if is_temp else "module.dht.read_humidity",
                        properties={"gpio": g, "sensor_type": stype},
                        position=NodePosition(x=40 + step_idx * 270, y=240),
                    )
                )
                edges.append(
                    GraphEdge(
                        id=f"ed_{graph_id}_{len(edges) + 1}",
                        source_node=nid,
                        source_port="temp" if is_temp else "humidity",
                        target_node=target_node,
                        target_port=target_port,
                        kind=PortKind.DATA,
                    )
                )
                return True
            # millis()
            if re.match(r"^millis\s*\(\s*\)$", expr):
                nid = f"{graph_id}_expr_{len(nodes) + 1}"
                nodes.append(
                    BlockNode(
                        id=nid,
                        type="time.millis",
                        position=NodePosition(x=40 + step_idx * 270, y=240),
                    )
                )
                edges.append(
                    GraphEdge(
                        id=f"ed_{graph_id}_{len(edges) + 1}",
                        source_node=nid,
                        source_port="ms",
                        target_node=target_node,
                        target_port=target_port,
                        kind=PortKind.DATA,
                    )
                )
                return True
            return False

        for raw_stmt in _split_top_level_statements(body):
            stmt = raw_stmt.strip()
            if not stmt:
                continue

            # Serial.begin(115200)
            m = re.match(r"^Serial\.begin\s*\(\s*(\d+)\s*\)$", stmt)
            if m:
                add_exec_block("comm.serial_begin", {"baud_rate": m.group(1)})
                continue

            # pinMode(pin, MODE)
            m = re.match(r"^pinMode\s*\(\s*([^,]+?)\s*,\s*([A-Z_]+)\s*\)$", stmt)
            if m:
                g = _parse_pin_expr(m.group(1), pin_symbols, mcu.family)
                mode_raw = m.group(2)
                if g is not None:
                    mode_map = {
                        "OUTPUT": ("digital_out", GpioMode.DIGITAL_OUT, PullMode.NONE),
                        "INPUT": ("digital_in", GpioMode.DIGITAL_IN, PullMode.NONE),
                        "INPUT_PULLUP": ("digital_in_pullup", GpioMode.DIGITAL_IN, PullMode.PULL_UP),
                        "INPUT_PULLDOWN": ("digital_in_pulldown", GpioMode.DIGITAL_IN, PullMode.PULL_DOWN),
                    }
                    blk_mode, gmode, pull = mode_map.get(
                        mode_raw, ("digital_in", GpioMode.DIGITAL_IN, PullMode.NONE)
                    )
                    _ensure_gpio_mode(g, gmode, pull)
                    add_exec_block("gpio.configure", {"mode": blk_mode}, gpio_for_ref=g)
                    continue

            # digitalWrite(pin, HIGH/LOW)
            m = re.match(r"^digitalWrite\s*\(\s*([^,]+?)\s*,\s*(.+)\)$", stmt)
            if m:
                g = _parse_pin_expr(m.group(1), pin_symbols, mcu.family)
                lvl_raw = m.group(2).strip()
                if g is not None:
                    _ensure_gpio_mode(g, GpioMode.DIGITAL_OUT)
                    lvl = "LOW" if lvl_raw.upper() in {"LOW", "0", "FALSE"} else "HIGH"
                    nid = add_exec_block("gpio.digital_write", {"level": lvl}, gpio_for_ref=g)
                    if lvl_raw.upper() not in {"HIGH", "LOW", "1", "0", "TRUE", "FALSE"}:
                        attach_expr_node(lvl_raw, nid, "level")
                    continue

            # analogWrite(pin, duty)
            m = re.match(r"^analogWrite\s*\(\s*([^,]+?)\s*,\s*(.+)\)$", stmt)
            if m:
                g = _parse_pin_expr(m.group(1), pin_symbols, mcu.family)
                duty_raw = m.group(2).strip()
                if g is not None:
                    _ensure_gpio_mode(g, GpioMode.PWM)
                    duty_val = int(duty_raw) if duty_raw.isdigit() else 128
                    nid = add_exec_block("gpio.pwm_write", {"duty": duty_val}, gpio_for_ref=g)
                    if not duty_raw.isdigit():
                        attach_expr_node(duty_raw, nid, "duty")
                    continue

            # dacWrite(pin, val)
            m = re.match(r"^dacWrite\s*\(\s*([^,]+?)\s*,\s*(.+)\)$", stmt)
            if m:
                g = _parse_pin_expr(m.group(1), pin_symbols, mcu.family)
                val_raw = m.group(2).strip()
                if g is not None:
                    _ensure_gpio_mode(g, GpioMode.DAC)
                    val_num = int(val_raw) if val_raw.isdigit() else 128
                    nid = add_exec_block("gpio.dac_write", {"value": val_num}, gpio_for_ref=g)
                    if not val_raw.isdigit():
                        attach_expr_node(val_raw, nid, "value")
                    continue

            # delay(ms)
            m = re.match(r"^delay\s*\(\s*(.+)\)$", stmt)
            if m:
                arg = m.group(1).strip()
                ms_val = int(arg) if arg.isdigit() else 500
                nid = add_exec_block("time.delay", {"ms": ms_val})
                if not arg.isdigit():
                    attach_expr_node(arg, nid, "ms")
                continue

            # Serial.print / Serial.println
            m = re.match(r"^Serial\.(println|print)\s*\(\s*(.*)\)$", stmt)
            if m:
                newline = m.group(1) == "println"
                arg = m.group(2).strip()
                lit = _parse_string_literal(arg)
                nid = add_exec_block(
                    "comm.serial_print",
                    {"text": lit if lit is not None else arg, "newline": newline},
                )
                if lit is None and arg:
                    attach_expr_node(arg, nid, "message")
                continue

            # WiFi.begin(ssid, password)
            m = re.match(r"^WiFi\.begin\s*\(\s*([^,]+?)\s*,\s*(.+)\)$", stmt)
            if m:
                ssid = _parse_string_literal(m.group(1)) or m.group(1).strip()
                pwd = _parse_string_literal(m.group(2)) or m.group(2).strip()
                add_exec_block("module.wifi.connect", {"ssid": ssid, "password": pwd})
                continue

            # Skip WiFi.mode(...) companion line when already handled by module.wifi.connect
            if re.match(r"^WiFi\.mode\s*\(", stmt):
                continue

            # dht.begin()
            m = re.match(r"^([A-Za-z_][A-Za-z0-9_]*)\.begin\s*\(\s*\)$", stmt)
            if m and m.group(1) in dht_objects:
                g, stype = dht_objects[m.group(1)]
                add_exec_block("module.dht.begin", {"gpio": g, "sensor_type": stype}, gpio_for_ref=g)
                continue

            # Variable assignment: foo = expr;
            m = re.match(r"^([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.+)$", stmt)
            if m and m.group(1) in var_by_name:
                vname, rhs = m.group(1), m.group(2).strip()
                nid = add_exec_block("data.var_set", {"variable_id": var_by_name[vname].id})
                if not attach_expr_node(rhs, nid, "value"):
                    # Fallback literal node so required 'value' input is connected
                    lit_id = f"{graph_id}_lit_{len(nodes) + 1}"
                    pvar = var_by_name[vname]
                    if pvar.data_type == DataType.BOOL:
                        nodes.append(
                            BlockNode(
                                id=lit_id,
                                type="data.const_bool",
                                properties={"value": rhs.lower() == "true"},
                                position=NodePosition(x=40 + step_idx * 270, y=240),
                            )
                        )
                    elif pvar.data_type == DataType.STRING:
                        nodes.append(
                            BlockNode(
                                id=lit_id,
                                type="data.const_string",
                                properties={"value": _parse_string_literal(rhs) or rhs},
                                position=NodePosition(x=40 + step_idx * 270, y=240),
                            )
                        )
                    else:
                        try:
                            num_v: float | int = (
                                int(rhs)
                                if pvar.data_type == DataType.INT
                                else float(rhs.rstrip("fF"))
                            )
                        except ValueError:
                            num_v = 0
                        nodes.append(
                            BlockNode(
                                id=lit_id,
                                type="data.const_number",
                                properties={"value": num_v, "as_int": pvar.data_type == DataType.INT},
                                position=NodePosition(x=40 + step_idx * 270, y=240),
                            )
                        )
                    edges.append(
                        GraphEdge(
                            id=f"ed_{graph_id}_{len(edges) + 1}",
                            source_node=lit_id,
                            source_port="value",
                            target_node=nid,
                            target_port="value",
                            kind=PortKind.DATA,
                        )
                    )
                continue

            unmapped_lines.append(f"{graph_id}: {stmt[:120]}")

        return GraphContainer(id=graph_id, name=name, kind=kind, nodes=nodes, edges=edges)

    project.graphs.setup = _reconstruct_graph("setup", "Setup", "setup", setup_body)
    project.graphs.loop = _reconstruct_graph("loop", "Loop", "loop", loop_body)

    if unmapped_lines:
        warnings.append(
            f"{len(unmapped_lines)} instrução(ões) C++ avançada(s) não mapeada(s) para blocos visuais; "
            "revise os blocos reconstruídos ou use regiões USER_CODE_BEGIN/END."
        )

    report = EspImportReport(
        source_path=str(src),
        source_format=source_format,
        project_name=project.metadata.name,
        detected_board_id=board.id,
        detected_mcu_id=mcu.id,
        detected_framework=framework,
        detected_pins=sorted(detected_pins),
        detected_variables=[v.name for v in project.variables],
        setup_blocks_count=len(project.graphs.setup.nodes),
        loop_blocks_count=len(project.graphs.loop.nodes),
        unmapped_lines=unmapped_lines,
        warnings=warnings,
    )
    return project, report
