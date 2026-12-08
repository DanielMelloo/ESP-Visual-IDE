"""KiCad (.kicad_sym) S-expression symbol importer preserving origin and unverified status (PRD Section 14)."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from esp_ide.components.models import ComponentDefinition, ComponentElectricalLimits, TerminalSpec
from esp_ide.core.provenance import Provenance, VerificationStatus
from esp_ide.packages.loader import PackageManager
from esp_ide.packages.models import (
    LoadedPackage,
    PackageCompatibility,
    PackageContents,
    PackageKind,
    PackageManifest,
    TrustLevel,
)


class KiCadImportError(Exception):
    """Raised when a .kicad_sym file cannot be parsed or contains no symbols."""


def _tokenize_sexpr(text: str) -> list[str]:
    tokens: list[str] = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch.isspace():
            i += 1
        elif ch in ("(", ")"):
            tokens.append(ch)
            i += 1
        elif ch == '"':
            buf = ['"']
            i += 1
            while i < n:
                c = text[i]
                buf.append(c)
                i += 1
                if c == "\\" and i < n:
                    buf.append(text[i])
                    i += 1
                elif c == '"':
                    break
            tokens.append("".join(buf))
        else:
            start = i
            while i < n and not text[i].isspace() and text[i] not in ("(", ")"):
                i += 1
            tokens.append(text[start:i])
    return tokens


def _parse_sexpr(text: str) -> list[Any]:
    tokens = _tokenize_sexpr(text)
    pos = 0

    def parse_item() -> Any:
        nonlocal pos
        if pos >= len(tokens):
            raise KiCadImportError("Fim inesperado ao analisar S-expression KiCad.")
        tok = tokens[pos]
        if tok == "(":
            pos += 1
            items: list[Any] = []
            while pos < len(tokens) and tokens[pos] != ")":
                items.append(parse_item())
            if pos >= len(tokens) or tokens[pos] != ")":
                raise KiCadImportError("Parêntese não fechado em arquivo .kicad_sym.")
            pos += 1
            return items
        if tok == ")":
            raise KiCadImportError("Parêntese ')' inesperado em arquivo .kicad_sym.")
        pos += 1
        if tok.startswith('"') and tok.endswith('"') and len(tok) >= 2:
            return tok[1:-1].replace('\\"', '"').replace("\\\\", "\\")
        return tok

    roots: list[Any] = []
    while pos < len(tokens):
        roots.append(parse_item())
    return roots


def _slug(raw: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", raw.lower()).strip("-")
    return s or "kicad-symbol"


def _infer_terminal_kind(kicad_elec_type: str, pin_name: str) -> tuple[str, str | None]:
    name_up = pin_name.upper()
    if any(k in name_up for k in ("GND", "VSS", "NEG", "KATHODE", "CATHODE")):
        return ("gnd", "negative")
    if any(k in name_up for k in ("VCC", "VDD", "3V3", "3.3V", "5V", "VIN", "V+", "ANODE")):
        return ("power", "positive")
    if "SDA" in name_up:
        return ("i2c_sda", None)
    if "SCL" in name_up:
        return ("i2c_scl", None)
    if any(k in name_up for k in ("ADC", "AIN", "WIPER", "AOUT")):
        return ("analog", None)
    if kicad_elec_type in {"power_in", "power_out"}:
        return ("power", "positive")
    if kicad_elec_type == "passive":
        return ("passive", None)
    return ("digital", None)


def _infer_category_and_symbol(ref: str, name: str) -> tuple[str, str]:
    up = f"{ref} {name}".upper()
    if "LED" in up:
        return ("led", "led")
    if ref.upper().startswith("R") or "RESIST" in up:
        return ("resistor", "resistor")
    if ref.upper().startswith("SW") or "BTN" in up or "BUTTON" in up:
        return ("button", "button")
    if "POT" in up:
        return ("sensor", "potentiometer")
    if "RELAY" in up:
        return ("relay", "relay")
    if "OLED" in up or "LCD" in up or "SSD1306" in up:
        return ("display", "display")
    return ("sensor", "sensor")


def _collect_pins(node: list[Any], out: list[tuple[str, str, str]]) -> None:
    """Recursively collect (electrical_type, pin_name, pin_number) from symbol & sub-units."""
    for child in node:
        if not isinstance(child, list) or not child:
            continue
        head = child[0]
        if head == "pin" and len(child) >= 3:
            elec_type = str(child[1])
            pin_name = ""
            pin_num = ""
            for sub in child[2:]:
                if isinstance(sub, list) and len(sub) >= 2:
                    if sub[0] == "name":
                        pin_name = str(sub[1])
                    elif sub[0] == "number":
                        pin_num = str(sub[1])
            out.append((elec_type, pin_name, pin_num))
        elif head == "symbol":
            _collect_pins(child[2:], out)


def parse_kicad_sym_to_components(
    content: str,
    source_filename: str = "imported.kicad_sym",
) -> list[ComponentDefinition]:
    """Parse a KiCad .kicad_sym library string into unverified ComponentDefinitions."""
    roots = _parse_sexpr(content)
    lib_root = next(
        (r for r in roots if isinstance(r, list) and r and r[0] == "kicad_symbol_lib"),
        None,
    )
    if lib_root is None:
        raise KiCadImportError("Arquivo não contém cabeçalho '(kicad_symbol_lib ...)' válido.")

    components: list[ComponentDefinition] = []
    for item in lib_root[1:]:
        if not isinstance(item, list) or len(item) < 2 or item[0] != "symbol":
            continue
        sym_name = str(item[1])
        props: dict[str, str] = {}
        for sub in item[2:]:
            if isinstance(sub, list) and len(sub) >= 3 and sub[0] == "property":
                props[str(sub[1])] = str(sub[2])

        raw_pins: list[tuple[str, str, str]] = []
        _collect_pins(item[2:], raw_pins)

        terminals: list[TerminalSpec] = []
        seen_ids: set[str] = set()
        for idx, (elec_type, pin_name, pin_num) in enumerate(raw_pins, start=1):
            clean_name = pin_name if pin_name and pin_name != "~" else f"P{pin_num or idx}"
            term_id = _slug(f"{clean_name}_{pin_num or idx}").replace("-", "_")
            if term_id in seen_ids:
                term_id = f"{term_id}_{idx}"
            seen_ids.add(term_id)
            kind, polarity = _infer_terminal_kind(elec_type, clean_name)
            label = f"{clean_name} ({pin_num})" if pin_num else clean_name
            terminals.append(
                TerminalSpec(
                    id=term_id,
                    label=label,
                    kind=kind,
                    polarity=polarity,
                    required=(elec_type != "no_connect"),
                )
            )

        ref = props.get("Reference", "U")
        val = props.get("Value", sym_name)
        desc = props.get("Description") or props.get("ki_description") or f"Símbolo importado do KiCad ({sym_name})."
        datasheet = props.get("Datasheet")
        if datasheet in {"~", ""}:
            datasheet = None

        category, symbol_key = _infer_category_and_symbol(ref, f"{sym_name} {val}")
        comp_id = f"kicad.{_slug(sym_name)}"

        components.append(
            ComponentDefinition(
                id=comp_id,
                name=val or sym_name,
                manufacturer="KiCad Import",
                model=sym_name,
                category=category,
                symbol=symbol_key,
                description=desc,
                terminals=terminals,
                electrical_limits=ComponentElectricalLimits(),
                wiring_notes=[
                    "Importado automaticamente de arquivo .kicad_sym. "
                    "Revise tensões máximas, correntes e polaridade no datasheet antes de energizar."
                ],
                required_libraries=[],
                provenance=Provenance(
                    source=f"KiCad Symbol Import ({source_filename})",
                    source_url=datasheet,
                    version="imported",
                    verification_status=VerificationStatus.UNVERIFIED,
                    notes="Dados extraídos automaticamente de símbolo KiCad; revisão humana obrigatória.",
                ),
            )
        )

    if not components:
        raise KiCadImportError("Nenhum símbolo '(symbol ...)' encontrado no arquivo .kicad_sym.")
    return components


def import_kicad_sym_as_package(
    content: str,
    source_filename: str,
    package_manager: PackageManager,
) -> LoadedPackage:
    """Parse a .kicad_sym file, persist it as an untrusted user package, and load it live."""
    components = parse_kicad_sym_to_components(content, source_filename)
    stem = _slug(Path(source_filename).stem)
    pkg_id = f"kicad.{stem}"

    dest = package_manager.user_dir / pkg_id
    comp_dir = dest / "components"
    comp_dir.mkdir(parents=True, exist_ok=True)

    rel_paths: list[str] = []
    for comp in components:
        fname = f"{_slug(comp.model or comp.id)}.json"
        rel = f"components/{fname}"
        (comp_dir / fname).write_text(
            json.dumps(comp.model_dump(mode="json"), indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        rel_paths.append(rel)

    manifest = PackageManifest(
        id=pkg_id,
        name=f"KiCad Import — {Path(source_filename).stem}",
        version="0.1.0",
        kind=PackageKind.COMPONENTS,
        author="KiCad Symbol Importer",
        description=(
            f"{len(components)} componente(s) extraído(s) de '{source_filename}'. "
            "Marcado como não verificado (unverified) até revisão."
        ),
        compatibility=PackageCompatibility(frameworks=["arduino"]),
        contents=PackageContents(components=rel_paths),
        provenance=Provenance(
            source=f"KiCad .kicad_sym ({source_filename})",
            version="0.1.0",
            verification_status=VerificationStatus.UNVERIFIED,
        ),
    )
    (dest / "package.json").write_text(
        json.dumps(manifest.model_dump(mode="json"), indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return package_manager.load_package_dir(dest, TrustLevel.UNTRUSTED)
