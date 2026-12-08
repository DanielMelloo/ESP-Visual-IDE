import React, { useCallback, useEffect, useRef, useState } from "react";

interface ResizeHandleProps {
  orientation: "vertical" | "horizontal";
  /** Direction multiplier: +1 means dragging right/down increases size, -1 means dragging left/up increases size */
  direction?: 1 | -1;
  onDelta: (deltaPx: number) => void;
  onReset?: () => void;
  title?: string;
}

export const ResizeHandle: React.FC<ResizeHandleProps> = ({
  orientation,
  direction = 1,
  onDelta,
  onReset,
  title = "Arraste para redimensionar (duplo clique para restaurar)",
}) => {
  const [dragging, setDragging] = useState(false);
  const lastPosRef = useRef<number>(0);

  const handlePointerDown = useCallback(
    (e: React.PointerEvent<HTMLDivElement>) => {
      e.preventDefault();
      lastPosRef.current = orientation === "vertical" ? e.clientX : e.clientY;
      setDragging(true);
      document.body.style.userSelect = "none";
      document.body.style.cursor =
        orientation === "vertical" ? "col-resize" : "row-resize";
    },
    [orientation]
  );

  useEffect(() => {
    if (!dragging) return;

    const handleMove = (e: PointerEvent) => {
      const curr = orientation === "vertical" ? e.clientX : e.clientY;
      const diff = (curr - lastPosRef.current) * direction;
      if (diff !== 0) {
        lastPosRef.current = curr;
        onDelta(diff);
      }
    };

    const handleUp = () => {
      setDragging(false);
      document.body.style.userSelect = "";
      document.body.style.cursor = "";
    };

    window.addEventListener("pointermove", handleMove);
    window.addEventListener("pointerup", handleUp);
    window.addEventListener("pointercancel", handleUp);
    return () => {
      window.removeEventListener("pointermove", handleMove);
      window.removeEventListener("pointerup", handleUp);
      window.removeEventListener("pointercancel", handleUp);
      document.body.style.userSelect = "";
      document.body.style.cursor = "";
    };
  }, [dragging, orientation, direction, onDelta]);

  return (
    <div
      className={`resize-handle resize-${orientation} ${dragging ? "dragging" : ""}`}
      onPointerDown={handlePointerDown}
      onDoubleClick={onReset}
      title={title}
      role="separator"
      aria-orientation={orientation}
    />
  );
};
