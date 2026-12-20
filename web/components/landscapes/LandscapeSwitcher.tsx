"use client";

import Link from "next/link";
import { landscapes, residentsLabel } from "@/data/landscapes";
import styles from "./LandscapeSwitcher.module.css";

const R = 30;
const W = R * Math.sqrt(3);

// Pointy-top hexagon, the same shape the landscape map draws its cells with.
const hexPoints = (cx: number, cy: number, r: number) =>
  Array.from({ length: 6 }, (_, i) => {
    const a = (Math.PI / 180) * (60 * i - 30);
    return `${(cx + r * Math.cos(a)).toFixed(1)},${(cy + r * Math.sin(a)).toFixed(1)}`;
  }).join(" ");

/** A row of small map-style hexagons, one per landscape; click an awake one to step into it. */
export default function LandscapeSwitcher({ current }: { current: string }) {
  return (
    <nav className={styles.switcher} aria-label="landscapes">
      <span className={styles.label}>landscapes</span>
      <div className={styles.row}>
        {landscapes.map((landscape) => {
          const open = landscape.status === "active";
          const selected = landscape.id === current;
          const body = (
            <>
              <svg
                width={W + 8}
                height={R * 2 + 8}
                viewBox={`${-W / 2 - 4} ${-R - 4} ${W + 8} ${R * 2 + 8}`}
                className={styles.hex}
              >
                <polygon
                  points={hexPoints(0, 0, R)}
                  className={open ? styles.built : styles.wild}
                  style={open ? { color: landscape.color } : undefined}
                  data-selected={selected}
                />
                {open && (
                  <text className={styles.count} y={4} textAnchor="middle">
                    {landscape.residents.count}
                  </text>
                )}
              </svg>
              <span className={styles.name}>
                {landscape.name.replace(/^the /i, "")}
              </span>
              <span className={styles.sub}>{residentsLabel(landscape)}</span>
            </>
          );
          const style = { "--accent": landscape.color } as React.CSSProperties;
          return open ? (
            <Link
              key={landscape.id}
              href={`/landscapes/${landscape.id}`}
              className={`${styles.item} cursor-hover`}
              data-selected={selected}
              aria-current={selected ? "page" : undefined}
              style={style}
            >
              {body}
            </Link>
          ) : (
            <div
              key={landscape.id}
              className={`${styles.item} ${styles.dormant}`}
            >
              {body}
            </div>
          );
        })}
      </div>
    </nav>
  );
}
