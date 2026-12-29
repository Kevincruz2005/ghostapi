import { useCallback, useEffect, useRef, useState } from "react";
import * as api from "./api.ts";

const BUSY = 900;
const QUIET = 5000;

/**
 * The desk as the backend sees it, asked for often while something is being read or learned.
 * Nothing is asked before it is wanted, so that people who only read about GhostAPI get no desk.
 */
export function useDesk(wanted: boolean) {
  const [desk, setDesk] = useState<api.Desk | null>(null);
  const [error, setError] = useState("");
  const timer = useRef<number>(undefined);
  const quickUntil = useRef(0);
  const again = useRef<() => Promise<void>>(async () => undefined);

  const refresh = useCallback(async () => {
    window.clearTimeout(timer.current);
    let busy = Date.now() < quickUntil.current;
    try {
      const next = await api.desk();
      const newest = next.events[0];
      busy ||= next.pages.some((p) => p.status === "new");
      busy ||=
        !!next.way?.practising || next.requests.some((r) => ["saved", "typing", "final", "doubt"].includes(r.state));
      busy ||= !!newest && Date.now() - Date.parse(newest.at) < 20_000;
      setDesk(next);
      setError("");
    } catch (problem) {
      setError(problem instanceof Error ? problem.message : "Something went wrong.");
    }
    timer.current = window.setTimeout(() => void again.current(), busy ? BUSY : QUIET);
  }, []);

  /** Look at once, and keep looking often for a while. */
  const watch = useCallback(async () => {
    quickUntil.current = Date.now() + 15_000;
    await refresh();
  }, [refresh]);

  const start = useCallback(
    async (fresh?: "empty" | "furnished") => {
      try {
        await (fresh ? api.openDesk(fresh === "empty") : api.enter());
        await watch();
        return true;
      } catch (problem) {
        setError(problem instanceof Error ? problem.message : "Something went wrong.");
        return false;
      }
    },
    [watch],
  );

  useEffect(() => {
    if (!wanted) return;
    again.current = refresh;
    const begin = async () => {
      if (!(await start())) timer.current = window.setTimeout(() => void begin(), QUIET);
    };
    void begin();
    return () => window.clearTimeout(timer.current);
  }, [wanted, refresh, start]);

  return { desk, error, watch, start };
}
