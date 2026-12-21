"use client";

import { useEffect, useState } from "react";
import styles from "./ServiceLauncher.module.css";

type State = "running" | "starting" | "stopped" | "error";

const POLL_MS = 2500;
const GIVE_UP_MS = 3 * 60 * 1000;

/**
 * Starts a Canopy service and follows it. The start request returns at once and the
 * page stays usable; this only watches, then offers the link when the service answers.
 */
export default function ServiceLauncher({
  id,
  name,
  url,
  popup,
  onClose,
}: {
  id: string;
  name: string;
  url: string;
  /** A tab opened at the click, so the app can open in it once it answers. */
  popup: Window | null;
  onClose: () => void;
}) {
  const [state, setState] = useState<State>("starting");
  const [message, setMessage] = useState("");

  // Once it answers, take the visitor there, then clear the notice.
  useEffect(() => {
    if (state !== "running") return;
    if (popup && !popup.closed) popup.location.href = url;
    else window.open(url, "_blank", "noopener,noreferrer");
    const timer = setTimeout(onClose, 4000);
    return () => clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [state]);

  // A tab opened for a start that failed has nothing to show.
  useEffect(() => {
    if (state === "error" && popup && !popup.closed) popup.close();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [state]);

  useEffect(() => {
    let alive = true;
    const began = Date.now();
    const api = `/api/landscapes/canopy/services/${id}`;

    const poll = async () => {
      if (!alive) return;
      try {
        const { state: next } = await (await fetch(api)).json();
        if (!alive) return;
        if (next === "running" || next === "error") return setState(next);
        if (Date.now() - began > GIVE_UP_MS) {
          setMessage("is taking longer than expected");
          return setState("error");
        }
      } catch {
        /* keep trying until the time is up */
      }
      setTimeout(poll, POLL_MS);
    };

    (async () => {
      try {
        const res = await fetch(api, {
          method: "POST",
          credentials: "same-origin",
        });
        if (res.status === 401) {
          setMessage("needs you to log in first");
          return setState("error");
        }
        const { state: first } = await res.json();
        if (!alive) return;
        if (first === "running") return setState("running");
      } catch {
        setMessage("could not be reached");
        return setState("error");
      }
      poll();
    })();

    return () => {
      alive = false;
    };
  }, [id]);

  return (
    <div className={`${styles.toast} ${styles[state] || ""}`}>
      <span className={styles.dot} />
      <span>
        {state === "running" ? (
          <>
            {name} is up ·{" "}
            <a href={url} target="_blank" rel="noopener noreferrer">
              Open ↗
            </a>
          </>
        ) : state === "error" ? (
          `${name} ${message || "did not start"}`
        ) : (
          `Starting ${name}… this can take a minute`
        )}
      </span>
      <button
        onClick={() => {
          if (state !== "running" && popup && !popup.closed) popup.close();
          onClose();
        }}
        aria-label="Dismiss"
      >
        ×
      </button>
    </div>
  );
}
