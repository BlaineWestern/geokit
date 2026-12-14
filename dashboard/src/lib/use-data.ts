"use client";
import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";

/** Load data from the API; reload when `deps` change, on refresh(), and every `pollMs`. */
export function useData<T>(load: () => Promise<T>, deps: unknown[] = [], pollMs?: number) {
  const loadRef = useRef(load);
  useLayoutEffect(() => { loadRef.current = load; });
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [tick, setTick] = useState(0);
  const key = JSON.stringify(deps);

  useEffect(() => {
    let alive = true;
    loadRef.current()
      .then((d) => { if (alive) { setData(d); setError(null); } })
      .catch((e) => { if (alive) setError(String(e?.message || e)); })
      .finally(() => { if (alive) setLoading(false); });
    return () => { alive = false; };
  }, [key, tick]);

  useEffect(() => {
    if (!pollMs) return;
    const t = setInterval(() => setTick((x) => x + 1), pollMs);
    return () => clearInterval(t);
  }, [pollMs]);

  const refresh = useCallback(() => setTick((x) => x + 1), []);
  return { data, error, loading, refresh };
}
