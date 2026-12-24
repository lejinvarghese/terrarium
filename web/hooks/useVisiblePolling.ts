import { useEffect, useRef } from "react";

/**
 * Calls `callback` once on mount and then every `intervalMs` while the tab is
 * visible. Polling stops when the tab is hidden and resumes with an immediate
 * refresh when it becomes visible again.
 *
 * `callback` should be stable (wrap it in useCallback); a new callback restarts
 * the polling with a fresh immediate call.
 */
export function useVisiblePolling(callback: () => void, intervalMs: number) {
  const latest = useRef(callback);
  latest.current = callback;

  useEffect(() => {
    let timer: ReturnType<typeof setInterval> | null = null;

    const start = () => {
      if (timer === null) {
        timer = setInterval(() => latest.current(), intervalMs);
      }
    };
    const stop = () => {
      if (timer !== null) {
        clearInterval(timer);
        timer = null;
      }
    };
    const onVisibilityChange = () => {
      if (document.visibilityState === "visible") {
        latest.current();
        start();
      } else {
        stop();
      }
    };

    latest.current();
    if (document.visibilityState === "visible") {
      start();
    }
    document.addEventListener("visibilitychange", onVisibilityChange);

    return () => {
      stop();
      document.removeEventListener("visibilitychange", onVisibilityChange);
    };
  }, [callback, intervalMs]);
}
