import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "./api";

/** Load JSON from the API; optionally poll while `pollWhile(data)` is true. */
export function useApi<T = any>(path: string | null, opts: { pollWhile?: (d: T) => boolean; intervalMs?: number } = {}) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState<boolean>(!!path);
  const pollRef = useRef(opts.pollWhile);
  pollRef.current = opts.pollWhile;

  const load = useCallback(async () => {
    if (!path) return;
    try {
      const d = await api<T>(path);
      setData(d);
      setError(null);
      return d;
    } catch (e: any) {
      setError(e.message || String(e));
    } finally {
      setLoading(false);
    }
  }, [path]);

  useEffect(() => {
    setLoading(!!path);
    setData(null);
    let timer: number | undefined;
    let stopped = false;
    const tick = async () => {
      const d = await load();
      if (!stopped && d && pollRef.current && pollRef.current(d)) {
        timer = window.setTimeout(tick, opts.intervalMs ?? 1500);
      }
    };
    tick();
    return () => {
      stopped = true;
      if (timer) window.clearTimeout(timer);
    };
  }, [load]);

  return { data, error, loading, reload: load, setData };
}
