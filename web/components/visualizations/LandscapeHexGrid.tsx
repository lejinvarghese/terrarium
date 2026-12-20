"use client";

/**
 * LandscapeHexGrid - Hexagonal map of every landscape in data/landscapes.ts
 *
 * Landscapes are laid out as a honeycomb, two to a row, in the order of the
 * data file. Active landscapes link to /landscapes/<id>; dormant ones are dimmed
 * and inert. Add a landscape to the data file and it appears here.
 *
 * Components: Hexagon.tsx (one hexagon), this file (layout and legend)
 */

import { useMemo } from "react";
import Hexagon from "./Hexagon";
import { landscapes, residentsLabel } from "@/data/landscapes";
import styles from "./LandscapeHexGrid.module.css";

const HEX_SIZE = 64; // Radius of each hexagon
const GAP = 8; // Space between neighbouring hexagons
const PER_ROW = 2;
const PADDING = 24;

export default function LandscapeHexGrid() {
  // Pointy-top hexagons: neighbours sit one hexagon width plus the gap apart,
  // rows are staggered by half of that, and every neighbour is equally close.
  const { positions, viewBox } = useMemo(() => {
    const pitch = Math.sqrt(3) * HEX_SIZE + GAP;
    const rowHeight = (pitch * Math.sqrt(3)) / 2;
    const half = (Math.sqrt(3) * HEX_SIZE) / 2;

    const positions = landscapes.map((_, i) => {
      const row = Math.floor(i / PER_ROW);
      const col = i % PER_ROW;
      return {
        cx: PADDING + half + col * pitch + (row % 2 === 1 ? pitch / 2 : 0),
        cy: PADDING + HEX_SIZE + row * rowHeight,
      };
    });

    const right = Math.max(...positions.map((p) => p.cx)) + half + PADDING;
    const bottom = Math.max(...positions.map((p) => p.cy)) + HEX_SIZE + PADDING;
    return { positions, viewBox: `0 0 ${right} ${bottom}` };
  }, []);

  return (
    <div className={styles.container}>
      <svg
        className={styles.svg}
        viewBox={viewBox}
        preserveAspectRatio="xMidYMid meet"
        role="group"
        aria-label="landscapes"
      >
        {landscapes.map((landscape, i) => (
          <Hexagon
            key={landscape.id}
            size={HEX_SIZE}
            color={landscape.color}
            agentCount={landscape.agentCount}
            caption={residentsLabel(landscape)}
            status={landscape.status}
            name={landscape.name}
            culture={landscape.culture}
            cx={positions[i].cx}
            cy={positions[i].cy}
            href={
              landscape.status === "active"
                ? `/landscapes/${landscape.id}`
                : undefined
            }
          />
        ))}
      </svg>
    </div>
  );
}
