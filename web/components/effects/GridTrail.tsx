"use client";

import { useEffect, useRef } from "react";
import styles from "./GridTrail.module.css";

interface GridTrailProps {
  cellSize?: number;
  trailColor?: string;
  fadeSpeed?: number;
  trailRadius?: number;
}

export default function GridTrail({
  cellSize = 40,
  trailColor = "#EBFA1D",
  fadeSpeed = 0.05,
  trailRadius = 2,
}: GridTrailProps) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const mouseRef = useRef({ x: -1000, y: -1000 });
  const gridRef = useRef<number[][]>([]);
  const requestRef = useRef<number>();

  useEffect(() => {
    // Respect reduced motion
    const prefersReducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    // Disable on touch devices
    const isTouchDevice = 'ontouchstart' in window || navigator.maxTouchPoints > 0;
    
    if (prefersReducedMotion || isTouchDevice) {
      return;
    }

    const canvas = canvasRef.current;
    if (!canvas) return;
    
    // Enable alpha, disable anti-aliasing for crisp lines
    const ctx = canvas.getContext("2d", { alpha: true });
    if (!ctx) return;

    // Convert hex to rgb
    const r = parseInt(trailColor.slice(1, 3), 16);
    const g = parseInt(trailColor.slice(3, 5), 16);
    const b = parseInt(trailColor.slice(5, 7), 16);

    let cols = 0;
    let rows = 0;
    let width = 0;
    let height = 0;

    const resizeCanvas = () => {
      width = window.innerWidth;
      height = window.innerHeight;
      canvas.width = width;
      canvas.height = height;
      cols = Math.ceil(width / cellSize);
      rows = Math.ceil(height / cellSize);
      
      // Initialize fresh grid on resize
      const newGrid = Array(cols).fill(0).map(() => Array(rows).fill(0));
      gridRef.current = newGrid;
    };

    window.addEventListener("resize", resizeCanvas);
    resizeCanvas();

    const handleMouseMove = (e: MouseEvent) => {
      mouseRef.current = { x: e.clientX, y: e.clientY };
    };
    window.addEventListener("mousemove", handleMouseMove);

    const animate = () => {
      // Clear canvas (transparent)
      ctx.clearRect(0, 0, width, height);

      const { x: mouseX, y: mouseY } = mouseRef.current;
      const mouseXGrid = Math.floor(mouseX / cellSize);
      const mouseYGrid = Math.floor(mouseY / cellSize);

      const grid = gridRef.current;

      // Activate cells around mouse
      for (let dx = -trailRadius; dx <= trailRadius; dx++) {
        for (let dy = -trailRadius; dy <= trailRadius; dy++) {
          const x = mouseXGrid + dx;
          const y = mouseYGrid + dy;

          if (x >= 0 && x < cols && y >= 0 && y < rows) {
            const distance = Math.sqrt(dx * dx + dy * dy);
            if (distance <= trailRadius) {
              const intensity = 1 - distance / trailRadius;
              grid[x][y] = Math.max(grid[x][y], intensity);
            }
          }
        }
      }

      // Draw grid lines
      ctx.strokeStyle = "rgba(197, 182, 175, 0.12)";
      ctx.lineWidth = 1;
      ctx.beginPath();
      
      for (let i = 0; i <= cols; i++) {
        ctx.moveTo(i * cellSize, 0);
        ctx.lineTo(i * cellSize, height);
      }
      for (let j = 0; j <= rows; j++) {
        ctx.moveTo(0, j * cellSize);
        ctx.lineTo(width, j * cellSize);
      }
      ctx.stroke();

      // Draw active cells and fade them
      for (let i = 0; i < cols; i++) {
        for (let j = 0; j < rows; j++) {
          if (grid[i] && grid[i][j] > 0) {
            ctx.fillStyle = `rgba(${r}, ${g}, ${b}, ${grid[i][j]})`;
            ctx.fillRect(i * cellSize, j * cellSize, cellSize, cellSize);
            
            // Fade out
            grid[i][j] -= fadeSpeed;
            if (grid[i][j] < 0) grid[i][j] = 0;
          }
        }
      }

      requestRef.current = requestAnimationFrame(animate);
    };

    requestRef.current = requestAnimationFrame(animate);

    return () => {
      window.removeEventListener("resize", resizeCanvas);
      window.removeEventListener("mousemove", handleMouseMove);
      if (requestRef.current) cancelAnimationFrame(requestRef.current);
    };
  }, [cellSize, trailColor, fadeSpeed, trailRadius]);

  return (
    <div className={styles.gridTrail}>
      <canvas ref={canvasRef} />
    </div>
  );
}
