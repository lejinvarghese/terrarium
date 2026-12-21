"use client";

import { useEffect, useRef, useState } from "react";
import styles from "./MeanwhileView.module.css";

interface Headline {
  text: string;
  domain: string;
  kind: string;
}

const GLYPHS = "01ｱｲｳｴｵｶｷｸｹｺｻｼｽｾｿﾀﾁﾂﾃﾄ<>/\\|=+*";
const ROTATE_MS = 6000;

/**
 * Meanwhile as a picture: code rain behind the headlines it last gathered. The rain is
 * only a canvas; the headlines are read from Meanwhile's own cache, which it keeps up
 * to date, so this view changes nothing about how Meanwhile works.
 */
export default function MeanwhileView({ onClose }: { onClose: () => void }) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const [items, setItems] = useState<Headline[]>([]);
  const [at, setAt] = useState<string | null>(null);
  const [places, setPlaces] = useState<string[]>([]);
  const [index, setIndex] = useState(0);

  useEffect(() => {
    fetch("/api/landscapes/canopy/meanwhile")
      .then((res) => res.json())
      .then((data) => {
        setItems(data.items || []);
        setAt(data.at);
        setPlaces(data.places || []);
      })
      .catch(console.error);
  }, []);

  useEffect(() => {
    if (items.length < 2) return;
    const timer = setInterval(
      () => setIndex((i) => (i + 1) % items.length),
      ROTATE_MS,
    );
    return () => clearInterval(timer);
  }, [items]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  // the rain: one falling column per 16px, dimmed a little each frame
  useEffect(() => {
    const canvas = canvasRef.current;
    const ctx = canvas?.getContext("2d");
    if (!canvas || !ctx) return;
    const size = () => {
      canvas.width = window.innerWidth;
      canvas.height = window.innerHeight;
    };
    size();
    const columns = () => Math.ceil(canvas.width / 16);
    let drops = Array.from({ length: columns() }, () => Math.random() * -50);
    let frame = 0;
    let raf = 0;
    const draw = () => {
      raf = requestAnimationFrame(draw);
      if (frame++ % 2) return; // about 30fps is plenty for rain
      ctx.fillStyle = "rgba(2, 8, 7, 0.12)";
      ctx.fillRect(0, 0, canvas.width, canvas.height);
      ctx.fillStyle = "#06d6a0";
      ctx.font = "14px monospace";
      drops.forEach((y, i) => {
        const glyph = GLYPHS[Math.floor(Math.random() * GLYPHS.length)];
        ctx.fillText(glyph, i * 16, y * 16);
        drops[i] = y * 16 > canvas.height && Math.random() > 0.975 ? 0 : y + 1;
      });
    };
    draw();
    const onResize = () => {
      size();
      drops = Array.from({ length: columns() }, () => Math.random() * -50);
    };
    window.addEventListener("resize", onResize);
    return () => {
      cancelAnimationFrame(raf);
      window.removeEventListener("resize", onResize);
    };
  }, []);

  const current = items[index];
  const asOf = at
    ? new Date(at).toLocaleDateString("en-US", {
        month: "short",
        day: "numeric",
        year: "numeric",
      })
    : null;

  return (
    <div className={styles.overlay} onClick={onClose}>
      <canvas ref={canvasRef} className={styles.canvas} />
      <div className={styles.panel}>
        {current ? (
          <>
            <div className={styles.kind}>
              {current.kind === "local"
                ? places.join(" · ") || "Near you"
                : "World news"}
            </div>
            <div key={index} className={styles.headline}>
              {current.text}
            </div>
            <div className={styles.source}>{current.domain}</div>
          </>
        ) : (
          <div className={styles.headline}>
            Nothing gathered yet. Run meanwhile once and its headlines will fall
            here.
          </div>
        )}
      </div>
      <div className={styles.footer}>
        Meanwhile{asOf ? ` · gathered ${asOf}` : ""} · click or Esc to close
      </div>
    </div>
  );
}
