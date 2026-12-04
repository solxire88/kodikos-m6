import { useCallback, useEffect, useState } from "react";
import { ApiError } from "./api";

export type Loaded<T> =
  { state: "loading" } | { state: "error"; error: ApiError } | { state: "ready"; data: T };

/** Run `load` when `key` changes; ignore results that arrive after the key moved on. */
export function useLoad<T>(load: () => Promise<T>, key: string) {
  const [result, setResult] = useState<Loaded<T>>({ state: "loading" });
  const [round, setRound] = useState(0);

  useEffect(() => {
    let live = true;
    setResult({ state: "loading" });
    load().then(
      (data) => live && setResult({ state: "ready", data }),
      (err: unknown) =>
        live &&
        setResult({
          state: "error",
          error: err instanceof ApiError ? err : new ApiError(0, "error.generic"),
        }),
    );
    return () => {
      live = false;
    };
    // `load` is recreated each render; `key` and `round` say when to fetch again.
  }, [key, round]);

  const reload = useCallback(() => setRound((r) => r + 1), []);
  return [result, reload] as const;
}
