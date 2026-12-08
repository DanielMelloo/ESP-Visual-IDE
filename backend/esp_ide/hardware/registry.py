"""In-memory registry for loaded MCUs and Boards, populated from versioned packages."""

from __future__ import annotations

from esp_ide.hardware.models import BoardDefinition, McuDefinition


class HardwareRegistry:
    def __init__(self) -> None:
        self._mcus: dict[str, McuDefinition] = {}
        self._boards: dict[str, BoardDefinition] = {}
        self._mcu_package_map: dict[str, str] = {}
        self._board_package_map: dict[str, str] = {}

    def clear(self) -> None:
        self._mcus.clear()
        self._boards.clear()
        self._mcu_package_map.clear()
        self._board_package_map.clear()

    def register_mcu(self, mcu: McuDefinition, package_id: str) -> None:
        self._mcus[mcu.id] = mcu
        self._mcu_package_map[mcu.id] = package_id

    def register_board(self, board: BoardDefinition, package_id: str) -> None:
        self._boards[board.id] = board
        self._board_package_map[board.id] = package_id

    def list_mcus(self) -> list[McuDefinition]:
        return sorted(self._mcus.values(), key=lambda m: (m.family, m.model))

    def list_boards(self) -> list[BoardDefinition]:
        return sorted(self._boards.values(), key=lambda b: (b.manufacturer, b.model))

    def get_mcu(self, mcu_id: str) -> McuDefinition | None:
        return self._mcus.get(mcu_id)

    def get_board(self, board_id: str) -> BoardDefinition | None:
        return self._boards.get(board_id)

    def get_board_with_mcu(self, board_id: str) -> tuple[BoardDefinition, McuDefinition] | None:
        board = self._boards.get(board_id)
        if board is None:
            return None
        mcu = self._mcus.get(board.mcu_id)
        if mcu is None:
            return None
        return board, mcu

    def package_for_board(self, board_id: str) -> str | None:
        return self._board_package_map.get(board_id)

    def package_for_mcu(self, mcu_id: str) -> str | None:
        return self._mcu_package_map.get(mcu_id)
