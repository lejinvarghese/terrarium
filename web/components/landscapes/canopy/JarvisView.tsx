"use client";

import { Suspense, useEffect } from "react";
import JarvisInterface from "@/components/jarvis/core/JarvisInterface";
import "@/styles/jarvis/variables.css";
import "@/styles/jarvis/animations.css";
import styles from "./JarvisView.module.css";

/**
 * Jarvis as a view over the Canopy map. The Canopy page only opens it after the access
 * login, and the metrics and services it reads check the session again on the server.
 */
export default function JarvisView({ onClose }: { onClose: () => void }) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  return (
    <div className={styles.overlay}>
      <Suspense fallback={<div className={styles.loading}>INITIALIZING</div>}>
        <JarvisInterface />
      </Suspense>
      <button className={styles.close} onClick={onClose} aria-label="Close">
        CLOSE · ESC
      </button>
    </div>
  );
}
