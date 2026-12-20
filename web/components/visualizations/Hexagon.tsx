"use client";

import { useMemo } from "react";
import Link from "next/link";
import styles from "./Hexagon.module.css";

interface HexagonProps {
  size: number;
  color: string;
  agentCount: number;
  status: "active" | "dead" | "dormant";
  name: string;
  culture: string;
  cx: number;
  cy: number;
  /** Text under the name; defaults to the resident count or the status. */
  caption?: string;
  /** Makes the hexagon a link; without it the hexagon is inert. */
  href?: string;
}

const DORMANT_TINT = "#6b6b6b";

/** Small seeded generator so a hexagon draws the same dots on the server and the client. */
function seededRandom(seed: string) {
  let h = 1779033703 ^ seed.length;
  for (let i = 0; i < seed.length; i++) {
    h = Math.imul(h ^ seed.charCodeAt(i), 3432918353);
    h = (h << 13) | (h >>> 19);
  }
  let a = h >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

export default function Hexagon({
  size,
  color,
  agentCount,
  status,
  name,
  culture,
  cx,
  cy,
  caption,
  href,
}: HexagonProps) {
  const text = caption ?? (agentCount > 0 ? `${agentCount} agents` : status);
  // Dormant landscapes keep a muted tint so they stay legible against the black page
  const tint = status === "active" ? color : DORMANT_TINT;

  // Calculate hexagon points
  const points = useMemo(() => {
    const pts = [];
    for (let i = 0; i < 6; i++) {
      const angle = (Math.PI / 3) * i - Math.PI / 2; // Start from top
      const x = cx + size * Math.cos(angle);
      const y = cy + size * Math.sin(angle);
      pts.push(`${x},${y}`);
    }
    return pts.join(" ");
  }, [cx, cy, size]);

  // One dot per resident, scattered inside the hexagon
  const dots = useMemo(() => {
    if (agentCount === 0) return [];

    const random = seededRandom(name);
    const dotPositions = [];
    // The dots drift in a pocket below the label so they never cover the text
    const pocketY = cy + size * 0.5;
    const pocketRx = size * 0.38;
    const pocketRy = size * 0.17;

    for (let i = 0; i < agentCount; i++) {
      const angle = random() * Math.PI * 2;
      const r = Math.sqrt(random());
      const x = cx + r * pocketRx * Math.cos(angle);
      const y = pocketY + r * pocketRy * Math.sin(angle);

      dotPositions.push({
        x,
        y,
        delay: random() * 3, // Staggered animation delay
        amplitude: 1.5 + random() * 2, // Vertical drift range
      });
    }

    return dotPositions;
  }, [agentCount, cx, cy, size, name]);

  const body = (
    <g
      className={`${styles.hexagonGroup} ${href ? styles.interactive : styles.inert}`}
    >
      {/* Hexagon border */}
      <polygon
        points={points}
        className={`${styles.hexagon} ${styles[status]} ${href ? "cursor-hover" : ""}`}
        style={{
          stroke: tint,
          fill: status === "active" ? `${color}10` : "transparent",
        }}
      />

      {/* Inner glow for active landscapes */}
      {status === "active" && (
        <polygon
          points={points}
          className={styles.hexagonGlow}
          style={{
            stroke: color,
            fill: `${color}08`,
          }}
        />
      )}

      {/* Resident dots */}
      {dots.map((dot, i) => (
        <circle
          key={i}
          cx={dot.x}
          cy={dot.y}
          r={status === "active" ? 1.5 : 1}
          className={`${styles.dot} ${styles[status]}`}
          style={{
            fill: tint,
            animationDelay: `${dot.delay}s`,
            // CSS variable for vertical movement amplitude
            ["--float-distance" as any]: `${dot.amplitude}px`,
          }}
        />
      ))}

      {/* Landscape label */}
      <text
        x={cx}
        y={cy - size * (dots.length > 0 ? 0.3 : 0.05)}
        className={styles.label}
        style={{ fill: tint }}
      >
        {name}
      </text>

      {/* Residents */}
      <text
        x={cx}
        y={cy + size * (dots.length > 0 ? -0.08 : 0.2)}
        className={styles.count}
        style={{ fill: tint, opacity: 0.6 }}
      >
        {text}
      </text>

      {/* Tooltip on hover */}
      <title>{`${name}\n${culture}\n${text}`}</title>
    </g>
  );

  return href ? (
    <Link href={href} aria-label={`${name}: ${text}`}>
      {body}
    </Link>
  ) : (
    body
  );
}
