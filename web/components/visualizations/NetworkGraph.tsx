import React, { useMemo } from "react";
import styles from "./NetworkGraph.module.css";

interface Agent {
  agent_id: string;
  agent_name: string;
}

interface Message {
  from_agent: string;
  to_agent: string;
}

interface Interaction {
  from: string;
  to: string;
  count: number;
}

interface Props {
  agents: Agent[];
  messages: Message[];
  /** extra directed interaction counts, e.g. who answered whom at the cafe */
  interactions?: Interaction[];
  selectedAgent: string | null;
  onSelectAgent: (id: string | null) => void;
  onHoverAgent?: (id: string | null, x: number, y: number) => void;
}

export const NODE_COLORS = [
  "#00FFF2",
  "#B565D8",
  "#06D6A0",
  "#FF6B35",
  "#EBFA1D",
  "#FF4D8D",
  "#6EA8FF",
];

export default function NetworkGraph({
  agents,
  messages,
  interactions = [],
  selectedAgent,
  onSelectAgent,
  onHoverAgent,
}: Props) {
  // Parse targets to IDs
  const getTargetId = (targetStr: string) => {
    if (!targetStr) return null;
    const t = targetStr.toLowerCase();
    if (t === "all" || t === "main") return "all";
    const found = agents.find(
      (a) =>
        t.includes(a.agent_id.toLowerCase()) ||
        t.includes(a.agent_name.toLowerCase()),
    );
    return found ? found.agent_id : null;
  };

  const graphData = useMemo(() => {
    const nodes = agents.map((a, i) => {
      const angle = (i / agents.length) * 2 * Math.PI - Math.PI / 2;
      return {
        id: a.agent_id,
        name: a.agent_name,
        x: 50 + 40 * Math.cos(angle),
        y: 50 + 40 * Math.sin(angle),
        color: NODE_COLORS[i % NODE_COLORS.length],
      };
    });

    const connections: Record<string, number> = {};
    messages.forEach((m) => {
      const from = m.from_agent;
      const to = getTargetId(m.to_agent);
      if (from && to && to !== "all") {
        const key = `${from}->${to}`;
        connections[key] = (connections[key] || 0) + 1;
      }
    });

    interactions.forEach((i) => {
      const key = `${i.from}->${i.to}`;
      connections[key] = (connections[key] || 0) + i.count;
    });

    // Two-way traffic is the real signal: a pair that answers each other gets
    // its reciprocal share added on top, so mutual links outweigh one-way noise.
    const strength = (key: string) => {
      const [from, to] = key.split("->");
      return (
        connections[key] +
        Math.min(connections[key], connections[`${to}->${from}`] || 0)
      );
    };

    const edges = Object.keys(connections)
      .map((key) => {
        const [from, to] = key.split("->");
        const weight = strength(key);
        const source = nodes.find((n) => n.id === from);
        const target = nodes.find((n) => n.id === to);
        return { source, target, weight };
      })
      .filter((e) => e.source && e.target);

    // log scale, so one very chatty agent doesn't flatten every other link
    const maxWeight = Math.max(...edges.map((e) => e.weight), 1);

    return { nodes, edges, maxWeight };
  }, [agents, messages, interactions]);

  if (agents.length === 0)
    return <div className={styles.empty}>Loading network...</div>;

  return (
    <div className={styles.container}>
      <svg viewBox="0 0 100 100" className={styles.svg}>
        <defs>
          <marker
            id="arrowhead"
            markerWidth="3"
            markerHeight="3"
            refX="2"
            refY="1.5"
            orient="auto"
          >
            <polygon points="0 0, 3 1.5, 0 3" fill="rgba(235, 250, 29, 0.5)" />
          </marker>
        </defs>

        {/* Edges */}
        {graphData.edges.map((edge, i) => {
          if (!edge.source || !edge.target) return null;
          const isSelected =
            !selectedAgent ||
            edge.source.id === selectedAgent ||
            edge.target.id === selectedAgent;
          const opacity = isSelected ? 0.6 : 0.1;
          const scaled =
            Math.log1p(edge.weight) / Math.log1p(graphData.maxWeight);
          const strokeWidth = 0.3 + scaled * 1.7;

          // Calculate curve
          const dx = edge.target.x - edge.source.x;
          const dy = edge.target.y - edge.source.y;
          const dr = Math.sqrt(dx * dx + dy * dy) * 1.5; // Curve radius

          return (
            <g key={i}>
              <path
                d={`M ${edge.source.x} ${edge.source.y} Q ${50} ${50} ${edge.target.x} ${edge.target.y}`}
                fill="none"
                stroke={edge.source.color}
                strokeWidth={strokeWidth}
                strokeOpacity={opacity}
                className={styles.edgePath}
              />
              {isSelected && (
                <circle
                  r={strokeWidth * 0.8}
                  fill={edge.source.color}
                  style={{ color: edge.source.color }}
                  className={styles.packet}
                >
                  <animateMotion
                    dur={`${3 - scaled}s`}
                    repeatCount="indefinite"
                    path={`M ${edge.source.x} ${edge.source.y} Q ${50} ${50} ${edge.target.x} ${edge.target.y}`}
                  />
                </circle>
              )}
            </g>
          );
        })}

        {/* Nodes */}
        {graphData.nodes.map((node) => {
          const isSelected = selectedAgent === node.id;
          const isFaded = selectedAgent && !isSelected;

          return (
            <g
              key={node.id}
              transform={`translate(${node.x}, ${node.y})`}
              onClick={() => onSelectAgent(isSelected ? null : node.id)}
              onMouseEnter={(e) => {
                const r = e.currentTarget.getBoundingClientRect();
                onHoverAgent?.(node.id, r.right + 10, r.top);
              }}
              onMouseLeave={() => onHoverAgent?.(null, 0, 0)}
              className={styles.node}
              style={{ opacity: isFaded ? 0.3 : 1 }}
            >
              <circle
                r="3"
                fill="#111"
                stroke={isSelected ? "#fff" : node.color}
                strokeWidth="0.5"
              />
              <text
                y="8"
                textAnchor="middle"
                className={styles.nodeLabel}
                fill={isSelected ? "#fff" : "#aaa"}
              >
                {node.name}
              </text>
            </g>
          );
        })}
      </svg>
    </div>
  );
}
