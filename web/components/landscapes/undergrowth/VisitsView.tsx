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

const HEIGHT_PER_ROW = 7;
const LEFT = 24;
const RIGHT = 76;

/** Synths on the left, places on the right, a line for every synth that has walked to a place. */
export default function VisitsView({ agents, selectedAgent }: Props) {
  const [data, setData] = useState<VisitData | null>(null);
  const [place, setPlace] = useState<string | null>(null);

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
    const rows = Math.max(agents.length, data.places.length, 1);
    const height = rows * HEIGHT_PER_ROW + 10;
    const step = (count: number) => (height - 10) / Math.max(count, 1);
    const left = agents.map((a, i) => ({
      ...a,
      y: 5 + step(agents.length) * (i + 0.5),
      color: NODE_COLORS[i % NODE_COLORS.length],
      stats: data.agents.find((v) => v.id === a.agent_id),
    }));
    const right = data.places.map((p, i) => ({
      ...p,
      y: 5 + step(data.places.length) * (i + 0.5),
    }));
    const most = Math.max(...data.edges.map((e) => e.count), 1);
    return { left, right, height, most };
  }, [data, agents]);

  if (!data || !layout) return <div className={styles.empty}>Loading…</div>;
  if (data.total === 0)
    return <div className={styles.empty}>No walks yet.</div>;

  const lit = (e: Edge) =>
    (!selectedAgent || e.agent === selectedAgent) &&
    (!place || e.place === place);

  return (
    <div className={styles.wrap}>
      <div className={styles.summary}>
        {data.total} visits · {data.places.length} places walked to ·{" "}
        {data.neverVisited.length} named cells never visited
      </div>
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
            style={{
              opacity: selectedAgent && selectedAgent !== a.agent_id ? 0.3 : 1,
            }}
          >
            <circle
              cx={LEFT}
              cy={a.y}
              r="1.6"
              fill="#111"
              stroke={a.color}
              strokeWidth="0.4"
            />
            <text
              x={LEFT - 3}
              y={a.y + 0.8}
              textAnchor="end"
              className={styles.label}
              fill="#ccc"
            >
              {a.agent_name}
              {a.stats ? ` · home ${a.stats.home}/${a.stats.walks}` : ""}
            </text>
          </g>
        ))}
        {layout.right.map((p) => (
          <g
            key={p.name}
            className={styles.node}
            onClick={() => setPlace(place === p.name ? null : p.name)}
            style={{ opacity: place && place !== p.name ? 0.3 : 1 }}
          >
            <circle
              cx={RIGHT}
              cy={p.y}
              r="1.6"
              fill="#111"
              stroke="#EBFA1D"
              strokeWidth="0.4"
            />
            <text
              x={RIGHT + 3}
              y={p.y + 0.8}
              className={styles.label}
              fill="#ccc"
            >
              {p.name} · {p.visits}
            </text>
          </g>
        ))}
      </svg>
      <div className={styles.note}>
        Lines are walks to a place, thicker for more. “home n/m” is the walks a
        synth spent at its own home. Click a place to follow who goes there;
        pick a synth on the left list to follow where one goes.
      </div>
    </div>
  );
}
