"use client";

import { useEffect, useRef } from "react";
import styles from "./PointCloudAnimation.module.css";

export default function PointCloudAnimation() {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const animationFrameRef = useRef<number>();

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;

    const ctx = canvas.getContext("2d", { alpha: false });
    if (!ctx) return;

    // Set canvas size responsively
    const updateCanvasSize = () => {
      const container = canvas.parentElement;
      if (!container) return;

      const containerWidth = container.clientWidth;
      const aspectRatio = window.innerWidth < 768 ? 1.2 : 0.64;
      const width = Math.min(containerWidth, 1200);
      const height = width * aspectRatio;

      canvas.width = width;
      canvas.height = height;

      return { width, height };
    };

    const size = updateCanvasSize();
    if (!size) return;
    let { width, height } = size;

    // Generate 6000 points instead of 10000 to keep it lighter but visually similar
    const numPoints = 6000;
    const x = new Float32Array(numPoints);
    const y = new Float32Array(numPoints);
    for (let i = 0; i < numPoints; i++) {
      x[i] = i * (10000 / 6000); // Scale index so it spans the same function domain
      y[i] = x[i] / 235.0;
    }

    // Precalculate wave parameters
    const waveLength = 4 * Math.PI;
    const speed = 6;
    const waveWidth = waveLength / 2;
    const yFirst = y[0];
    const ySpan = y[numPoints - 1] - yFirst;

    // Create an offscreen canvas for the glowing dot to avoid recreating gradients
    const glowCanvas = document.createElement("canvas");
    glowCanvas.width = 10;
    glowCanvas.height = 10;
    const glowCtx = glowCanvas.getContext("2d");
    if (glowCtx) {
      const gradient = glowCtx.createRadialGradient(5, 5, 0, 5, 5, 4);
      gradient.addColorStop(0, "rgba(235, 250, 29, 1)");
      gradient.addColorStop(0.4, "rgba(235, 250, 29, 0.6)");
      gradient.addColorStop(1, "rgba(235, 250, 29, 0)");
      glowCtx.fillStyle = gradient;
      glowCtx.fillRect(0, 0, 10, 10);

      // Core
      glowCtx.fillStyle = "rgba(235, 250, 29, 0.9)";
      glowCtx.beginPath();
      glowCtx.arc(5, 5, 1.5, 0, 2 * Math.PI);
      glowCtx.fill();
    }

    let t = 0;
    const animate = () => {
      // Clear canvas with black background
      ctx.fillStyle = "#000000";
      ctx.fillRect(0, 0, width, height);

      const wavePosition = ((speed * t) / (2 * Math.PI)) % ySpan;
      const scaleX = width / 550;
      const scaleY = height / 350;
      const halfWidth = width / 2;

      ctx.fillStyle = "rgba(255, 255, 255, 0.75)";

      // Draw everything in one loop without allocating objects
      for (let i = 0; i < numPoints; i++) {
        const yi = y[i];
        const xi = x[i];

        const k = (4 + 3 * Math.sin(2 * yi - t)) * Math.cos(xi / 29.0);
        const e = yi / 8.0 - 13.0;
        const d = Math.sqrt(k * k + e * e);
        const c = d - t;
        const q =
          3 * Math.sin(2 * k) +
          0.3 / k +
          Math.sin(yi / 25.0) * k * (9 + 4 * Math.sin(9 * e - 3 * d + 2 * t));

        const px = (q + 30 * Math.cos(c)) * scaleX + halfWidth;
        const py = (400 - (q * Math.sin(c) + 39 * d - 220.0)) * scaleY;

        const distanceFromWave = Math.abs(
          ((yi - yFirst - wavePosition + ySpan / 2) % ySpan) - ySpan / 2,
        );

        if (distanceFromWave <= waveWidth) {
          // Draw pre-rendered glow image
          ctx.drawImage(glowCanvas, px - 5, py - 5);
        } else {
          // Draw simple rect instead of arc (huge performance boost)
          ctx.fillRect(px, py, 1.5, 1.5);
        }
      }

      t += 0.03;
      if (t > 2 * Math.PI) t = 0;

      animationFrameRef.current = requestAnimationFrame(animate);
    };

    animate();

    const handleResize = () => {
      const size = updateCanvasSize();
      if (size) {
        width = size.width;
        height = size.height;
      }
    };

    window.addEventListener("resize", handleResize);

    return () => {
      window.removeEventListener("resize", handleResize);
      if (animationFrameRef.current) {
        cancelAnimationFrame(animationFrameRef.current);
      }
    };
  }, []);

  return (
    <div className={styles.container}>
      <canvas ref={canvasRef} className={styles.canvas} />
    </div>
  );
}
