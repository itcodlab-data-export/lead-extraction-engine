"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError } from "./api";

interface State<T> { data: T | null; error: string | null; loading: boolean }

/** Fetch on mount and whenever `deps` change; `reload()` refetches. setState only happens in promise callbacks. */
export function useApi<T>(fn: () => Promise<T>, deps: unknown[] = []) {
  const [state, setState] = useState<State<T>>({ data: null, error: null, loading: true });
  const [tick, setTick] = useState(0);
  const fnRef = useRef(fn);
  useEffect(() => { fnRef.current = fn; });
  const key = JSON.stringify(deps);
  useEffect(() => {
    let live = true;
    fnRef.current().then(
      (data) => { if (live) setState({ data, error: null, loading: false }); },
      (e) => { if (live) setState((s) => ({ ...s, error: e instanceof ApiError ? e.message : "Network error", loading: false })); },
    );
    return () => { live = false; };
  }, [key, tick]);
  const reload = useCallback(() => setTick((t) => t + 1), []);
  return { ...state, reload };
}
