"""Dynamic package loader that discovers and imports packages without modifying core code."""

from __future__ import annotations

import io
import json
import shutil
import zipfile
from pathlib import Path

from esp_ide.adapters.models import LibraryAdapterDefinition
from esp_ide.adapters.registry import AdapterRegistry
from esp_ide.components.models import ComponentDefinition
from esp_ide.components.registry import ComponentRegistry
from esp_ide.hardware.models import BoardDefinition, McuDefinition
from esp_ide.hardware.registry import HardwareRegistry
from esp_ide.packages.models import LoadedPackage, PackageManifest, TrustLevel


class PackageLoadError(Exception):
    """Raised when a package manifest or its referenced definitions are invalid."""


def _safe_resolve_under(base_dir: Path, relative_path: str) -> Path:
    """Prevent path traversal when resolving files declared inside a package manifest."""
    candidate = (base_dir / relative_path).resolve()
    base_resolved = base_dir.resolve()
    try:
        candidate.relative_to(base_resolved)
    except ValueError as exc:
        raise PackageLoadError(
            f"Unsafe path '{relative_path}' escapes package root '{base_dir}'."
        ) from exc
    if not candidate.is_file():
        raise PackageLoadError(f"Declared package file not found: '{relative_path}'.")
    return candidate


class PackageManager:
    """Loads built-in and user-imported packages into Hardware and Component registries."""

    def __init__(
        self,
        builtin_dir: Path,
        user_dir: Path,
        hardware_registry: HardwareRegistry,
        component_registry: ComponentRegistry,
        adapter_registry: AdapterRegistry | None = None,
    ) -> None:
        self.builtin_dir = builtin_dir
        self.user_dir = user_dir
        self.hardware_registry = hardware_registry
        self.component_registry = component_registry
        self.adapter_registry = adapter_registry or AdapterRegistry()
        self._packages: dict[str, LoadedPackage] = {}
        self._load_errors: list[str] = []

    @property
    def load_errors(self) -> list[str]:
        return list(self._load_errors)

    def list_packages(self) -> list[LoadedPackage]:
        return sorted(self._packages.values(), key=lambda p: (p.trust_level != TrustLevel.BUILTIN, p.manifest.id))

    def get_package(self, package_id: str) -> LoadedPackage | None:
        return self._packages.get(package_id)

    def reload_all(self) -> list[LoadedPackage]:
        self.hardware_registry.clear()
        self.component_registry.clear()
        self.adapter_registry.clear()
        self._packages.clear()
        self._load_errors.clear()

        if self.builtin_dir.exists():
            self._scan_directory(self.builtin_dir, TrustLevel.BUILTIN)
        if self.user_dir.exists():
            self._scan_directory(self.user_dir, TrustLevel.UNTRUSTED)

        return self.list_packages()

    def _scan_directory(self, root_dir: Path, trust_level: TrustLevel) -> None:
        for child in sorted(root_dir.iterdir()):
            if not child.is_dir():
                continue
            manifest_path = child / "package.json"
            if not manifest_path.is_file():
                continue
            try:
                self.load_package_dir(child, trust_level)
            except Exception as exc:  # noqa: BLE001 - isolate bad external packages
                self._load_errors.append(f"Failed to load package at '{child.name}': {exc}")

    def load_package_dir(self, package_dir: Path, trust_level: TrustLevel) -> LoadedPackage:
        manifest_path = package_dir / "package.json"
        if not manifest_path.is_file():
            raise PackageLoadError(f"Missing package.json in '{package_dir}'.")

        raw_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest = PackageManifest.model_validate(raw_manifest)

        loaded_mcus: list[str] = []
        loaded_boards: list[str] = []
        loaded_components: list[str] = []
        loaded_adapters: list[str] = []
        warnings: list[str] = []

        if trust_level == TrustLevel.UNTRUSTED:
            warnings.append(
                "Pacote externo carregado como não confiável (untrusted). "
                "Revise pinagem e limites elétricos antes de usar em hardware real."
            )

        for rel_mcu in manifest.contents.mcus:
            mcu_file = _safe_resolve_under(package_dir, rel_mcu)
            mcu = McuDefinition.model_validate(json.loads(mcu_file.read_text(encoding="utf-8")))
            self.hardware_registry.register_mcu(mcu, manifest.id)
            loaded_mcus.append(mcu.id)

        for rel_board in manifest.contents.boards:
            board_file = _safe_resolve_under(package_dir, rel_board)
            board = BoardDefinition.model_validate(json.loads(board_file.read_text(encoding="utf-8")))
            if self.hardware_registry.get_mcu(board.mcu_id) is None:
                warnings.append(
                    f"Placa '{board.id}' referencia MCU '{board.mcu_id}' ainda não registrado."
                )
            self.hardware_registry.register_board(board, manifest.id)
            loaded_boards.append(board.id)

        for rel_comp in manifest.contents.components:
            comp_file = _safe_resolve_under(package_dir, rel_comp)
            comp = ComponentDefinition.model_validate(json.loads(comp_file.read_text(encoding="utf-8")))
            self.component_registry.register_component(comp, manifest.id)
            loaded_components.append(comp.id)

        for rel_adapter in manifest.contents.adapters:
            adapter_file = _safe_resolve_under(package_dir, rel_adapter)
            adapter = LibraryAdapterDefinition.model_validate(
                json.loads(adapter_file.read_text(encoding="utf-8"))
            )
            self.adapter_registry.register_adapter(adapter, manifest.id)
            loaded_adapters.append(adapter.id)

        loaded = LoadedPackage(
            manifest=manifest,
            trust_level=trust_level,
            source_path=str(package_dir.resolve()),
            loaded_mcus=loaded_mcus,
            loaded_boards=loaded_boards,
            loaded_components=loaded_components,
            loaded_adapters=loaded_adapters,
            warnings=warnings,
        )
        self._packages[manifest.id] = loaded
        return loaded

    def import_package_from_path(self, source_path: Path) -> LoadedPackage:
        """Import an external package from a folder or .zip archive into user_dir as untrusted."""
        source = source_path.resolve()
        if not source.exists():
            raise PackageLoadError(f"Path does not exist: '{source}'.")

        self.user_dir.mkdir(parents=True, exist_ok=True)

        if source.is_dir():
            manifest_path = source / "package.json"
            if not manifest_path.is_file():
                raise PackageLoadError("Diretório selecionado não contém package.json na raiz.")
            manifest = PackageManifest.model_validate(
                json.loads(manifest_path.read_text(encoding="utf-8"))
            )
            dest = self.user_dir / manifest.id
            if dest.exists():
                shutil.rmtree(dest)
            shutil.copytree(source, dest)
            return self.load_package_dir(dest, TrustLevel.UNTRUSTED)

        if source.is_file() and source.suffix.lower() == ".zip":
            return self._import_zip(source)

        raise PackageLoadError("Formato não suportado. Informe uma pasta de pacote ou arquivo .zip.")

    def _import_zip(self, zip_path: Path) -> LoadedPackage:
        staging = self.user_dir / f".staging_{zip_path.stem}"
        if staging.exists():
            shutil.rmtree(staging)
        staging.mkdir(parents=True, exist_ok=True)
        try:
            with zipfile.ZipFile(zip_path, "r") as zf:
                for member in zf.infolist():
                    target = (staging / member.filename).resolve()
                    try:
                        target.relative_to(staging.resolve())
                    except ValueError as exc:
                        raise PackageLoadError(f"Unsafe zip entry: '{member.filename}'.") from exc
                zf.extractall(staging)

            # Support both zip root containing package.json or a single nested folder
            pkg_root = staging
            if not (pkg_root / "package.json").is_file():
                subdirs = [p for p in staging.iterdir() if p.is_dir()]
                if len(subdirs) == 1 and (subdirs[0] / "package.json").is_file():
                    pkg_root = subdirs[0]
                else:
                    raise PackageLoadError("Arquivo .zip não contém package.json válido.")

            manifest = PackageManifest.model_validate(
                json.loads((pkg_root / "package.json").read_text(encoding="utf-8"))
            )
            dest = self.user_dir / manifest.id
            if dest.exists():
                shutil.rmtree(dest)
            shutil.copytree(pkg_root, dest)
            return self.load_package_dir(dest, TrustLevel.UNTRUSTED)
        finally:
            if staging.exists():
                shutil.rmtree(staging)

    def export_package_zip_bytes(self, package_id: str) -> bytes:
        """Export any loaded package as a portable .zip archive for community sharing."""
        pkg = self._packages.get(package_id)
        if pkg is None:
            raise PackageLoadError(f"Pacote '{package_id}' não encontrado.")
        root = Path(pkg.source_path)
        if not root.is_dir():
            raise PackageLoadError(f"Diretório do pacote não encontrado: '{root}'.")
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for item in sorted(root.rglob("*")):
                if item.is_file():
                    zf.write(item, arcname=str(item.relative_to(root)))
        return buf.getvalue()
