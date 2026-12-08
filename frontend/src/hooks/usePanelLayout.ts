import { useCallback, useEffect, useState } from "react";

export function usePersistedNumber(
  storageKey: string,
  defaultValue: number,
  min: number,
  max: number
): [number, (delta: number) => void, () => void] {
  const [value, setValue] = useState<number>(() => {
    try {
      const raw = window.localStorage.getItem(storageKey);
      if (raw !== null) {
        const parsed = Number(raw);
        if (Number.isFinite(parsed)) {
          return Math.min(max, Math.max(min, parsed));
        }
      }
    } catch {
      // ignore storage failure
    }
    return defaultValue;
  });

  useEffect(() => {
    try {
      window.localStorage.setItem(storageKey, String(Math.round(value)));
    } catch {
      // ignore storage failure
    }
  }, [storageKey, value]);

  const applyDelta = useCallback(
    (delta: number) => {
      setValue((prev) => Math.min(max, Math.max(min, prev + delta)));
    },
    [min, max]
  );

  const reset = useCallback(() => setValue(defaultValue), [defaultValue]);

  return [value, applyDelta, reset];
}

export function usePersistedBool(
  storageKey: string,
  defaultValue: boolean
): [boolean, (next: boolean | ((prev: boolean) => boolean)) => void] {
  const [value, setValue] = useState<boolean>(() => {
    try {
      const raw = window.localStorage.getItem(storageKey);
      if (raw === "true") return true;
      if (raw === "false") return false;
    } catch {
      // ignore storage failure
    }
    return defaultValue;
  });

  useEffect(() => {
    try {
      window.localStorage.setItem(storageKey, String(value));
    } catch {
      // ignore storage failure
    }
  }, [storageKey, value]);

  return [value, setValue];
}
