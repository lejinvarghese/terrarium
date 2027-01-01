"use client";

import { useCallback, useMemo, useState } from "react";
import { useVisiblePolling } from "@/hooks/useVisiblePolling";
import { NODE_COLORS } from "@/components/visualizations/NetworkGraph";
import styles from "./VisitsView.module.css";

interface Agent {
  agent_id: string;
  agent_name: string;
}
interface VisitAgent {
  id: string;
  name: string;
  home: number;
  walks: number;
}
interface Edge {
  agent: string;
  place: string;
  count: number;
  last: string;
}
interface VisitData {
  agents: VisitAgent[];
  places: { name: string; visits: number }[];
  edges: Edge[];
  neverVisited: string[];
  total: number;
}

interface Props {
  agents: Agent[];
  selectedAgent: string | null;
}

const HEIGHT_PER_ROW = 5;
const LEFT = 18;
const RIGHT = 58;

/** Synths on the left, places on the right, a line for every synth that has walked to a place. */
export default function VisitsView({ agents, selectedAgent }: Props) {
  const [data, setData] = useState<VisitData | null>(null);
  const [place, setPlace] = useState<string | null>(null);
  const [hovered, setHovered] = useState<{
    side: "left" | "right";
    id: string;
  } | null>(null);

  const load = useCallback(async () => {
    try {
      const res = await fetch("/api/landscapes/undergrowth/visits");
      setData(await res.json());
    } catch (e) {
      console.error(e);
    }
  }, []);
  useVisiblePolling(load, 30000);

  const layout = useMemo(() => {
    if (!data) return null;
    const everywhere = [
      ...data.places,
      ...data.neverVisited.map((name) => ({ name, visits: 0 })),
    ];
    const rows = Math.max(agents.length, everywhere.length, 1);
    const height = rows * HEIGHT_PER_ROW + 10;
    const step = (count: number) => (height - 10) / Math.max(count, 1);
    const tally = (key: "agent" | "place", id: string) => {
      const mine = data.edges.filter((e) => e[key] === id);
      return {
        visits: mine.reduce((n, e) => n + e.count, 0),
        distinct: mine.length,
      };
    };
    const left = agents.map((a, i) => ({
      ...a,
      ...tally("agent", a.agent_id),
      y: 5 + step(agents.length) * (i + 0.5),
      color: NODE_COLORS[i % NODE_COLORS.length],
    }));
    const right = everywhere.map((p, i) => ({
      ...p,
      ...tally("place", p.name),
      y: 5 + step(everywhere.length) * (i + 0.5),
    }));
    const most = Math.max(...data.edges.map((e) => e.count), 1);
    const strongest = (nodes: { visits: number }[]) =>
      Math.max(...nodes.map((n) => n.visits), 1);
    return {
      left,
      right,
      height,
      most,
      leftMost: strongest(left),
      rightMost: strongest(right),
    };
  }, [data, agents]);

  if (!data || !layout) return <div className={styles.empty}>Loading…</div>;
  if (data.total === 0)
    return <div className={styles.empty}>No walks yet.</div>;

  const lit = (e: Edge) =>
    (!selectedAgent || e.agent === selectedAgent) &&
    (!place || e.place === place) &&
    (!hovered || (hovered.side === "left" ? e.agent : e.place) === hovered.id);

  /** A node fills in the more it has been walked: faint for none, solid for the most. */
  const fill = (visits: number, most: number) => 0.08 + 0.92 * (visits / most);

  return (
    <div className={styles.wrap}>
      <svg viewBox={`0 0 100 ${layout.height}`} className={styles.svg}>
        {data.edges.map((e) => {
          const from = layout.left.find((a) => a.agent_id === e.agent);
          const to = layout.right.find((p) => p.name === e.place);
          if (!from || !to) return null;
          const width =
            0.3 + (Math.log1p(e.count) / Math.log1p(layout.most)) * 1.8;
          const mid = (LEFT + RIGHT) / 2;
          return (
            <path
              key={`${e.agent}-${e.place}`}
              className={styles.edge}
              d={`M ${LEFT} ${from.y} C ${mid} ${from.y} ${mid} ${to.y} ${RIGHT} ${to.y}`}
              stroke={from.color}
              strokeWidth={width}
              strokeOpacity={lit(e) ? 0.7 : 0.08}
            >
              <title>{`${from.agent_name} → ${e.place}: ${e.count} (last ${e.last})`}</title>
            </path>
          );
        })}
        {layout.left.map((a) => (
          <g
            key={a.agent_id}
            className={styles.node}
            onMouseEnter={() => setHovered({ side: "left", id: a.agent_id })}
            onMouseLeave={() => setHovered(null)}
            style={{
              opacity: selectedAgent && selectedAgent !== a.agent_id ? 0.3 : 1,
            }}
          >
            <circle
              cx={LEFT}
              cy={a.y}
              r="0.9"
              fill={a.color}
              fillOpacity={fill(a.visits, layout.leftMost)}
              stroke={a.color}
              strokeWidth="0.25"
            />
            <text
              x={LEFT - 2}
              y={a.y + 0.8}
              textAnchor="end"
              className={styles.label}
              fill="#ccc"
            >
              {a.agent_name}
              {hovered?.side === "left" && hovered.id === a.agent_id
                ? ` · ${a.distinct} places`
                : ""}
            </text>
          </g>
        ))}
        {layout.right.map((p) => (
          <g
            key={p.name}
            className={styles.node}
            onClick={() => setPlace(place === p.name ? null : p.name)}
            onMouseEnter={() => setHovered({ side: "right", id: p.name })}
            onMouseLeave={() => setHovered(null)}
            style={{
              opacity: place && place !== p.name ? 0.3 : 1,
            }}
          >
            <circle
              cx={RIGHT}
              cy={p.y}
              r="0.9"
              fill="#EBFA1D"
              fillOpacity={fill(p.visits, layout.rightMost)}
              stroke="#EBFA1D"
              strokeWidth="0.25"
            />
            <text
              x={RIGHT + 2}
              y={p.y + 0.8}
              className={styles.label}
              fill="#ccc"
            >
              {hovered?.side === "right" && hovered.id === p.name
                ? `${p.name} · ${p.distinct} synths`
                : p.name}
            </text>
          </g>
        ))}
      </svg>
    </div>
  );
}
