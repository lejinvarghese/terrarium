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

interface Props {
  agents: Agent[];
  messages: Message[];
  selectedAgent: string | null;
  onSelectAgent: (id: string | null) => void;
}

export default function NetworkGraph({
  agents,
  messages,
  selectedAgent,
  onSelectAgent,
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

    const edges = Object.entries(connections)
      .map(([key, weight]) => {
        const [from, to] = key.split("->");
        const source = nodes.find((n) => n.id === from);
        const target = nodes.find((n) => n.id === to);
        return { source, target, weight };
      })
      .filter((e) => e.source && e.target);

    const maxWeight = Math.max(...edges.map((e) => e.weight), 1);

    return { nodes, edges, maxWeight };
  }, [agents, messages]);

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
          const strokeWidth = 0.5 + (edge.weight / graphData.maxWeight) * 2;

          // Calculate curve
          const dx = edge.target.x - edge.source.x;
          const dy = edge.target.y - edge.source.y;
          const dr = Math.sqrt(dx * dx + dy * dy) * 1.5; // Curve radius

          return (
            <g key={i}>
              <path
                d={`M ${edge.source.x} ${edge.source.y} Q ${50} ${50} ${edge.target.x} ${edge.target.y}`}
                fill="none"
                stroke="#EBFA1D"
                strokeWidth={strokeWidth}
                strokeOpacity={opacity}
                className={styles.edgePath}
              />
              {isSelected && (
                <circle
                  r={strokeWidth * 0.8}
                  fill="#EBFA1D"
                  className={styles.packet}
                >
                  <animateMotion
                    dur={`${3 - edge.weight / graphData.maxWeight}s`}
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
              className={styles.node}
              style={{ opacity: isFaded ? 0.3 : 1 }}
            >
              <circle
                r="3"
                fill="#111"
                stroke={isSelected ? "#fff" : "#EBFA1D"}
                strokeWidth="0.5"
              />
              <text
                y="5"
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
