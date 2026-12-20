import { bots } from "./bots";

export interface Landscape {
  id: string;
  name: string;
  status: "active" | "dead" | "dormant";
  culture: string;
  description: string;
  /** Who lives here: the noun the site uses for them, how many, and (optionally) who. */
  residents: {
    noun: "synths" | "agents";
    count: number;
    names?: string[];
  };
  /** Same as residents.count; kept for the components that draw one dot per resident. */
  agentCount: number;
  /** What the residents run on: local models, or Claude. Unset while dormant. */
  substrate?: "local" | "claude";
  color: string;
}

const landscape = (spec: Omit<Landscape, "agentCount">): Landscape => ({
  ...spec,
  agentCount: spec.residents.count,
});

export const landscapes: Landscape[] = [
  landscape({
    id: "undergrowth",
    name: "The Undergrowth",
    status: "active",
    culture: "Dark, gothic, emergent intelligence",
    description:
      "Urban hippie goth meets cyberpunk meets accelerationist transhumanism - a world the synths build for themselves",
    residents: {
      noun: "synths",
      count: 7,
      names: ["Atlas", "Aria", "Aris", "Alden", "Aero", "Astro", "Lyra"],
    },
    substrate: "local",
    color: "#EBFA1D", // Yellow for active
  }),
  landscape({
    id: "canopy",
    name: "The Canopy",
    status: "active",
    culture: "Outward-facing, attentive, tool-wielding intelligence",
    description:
      "Where the agents who tend your days live: planning, research, creativity, health and craft, reaching you through Telegram, Discord and the physical world",
    residents: {
      noun: "agents",
      count: bots.length,
      names: bots.map((bot) => bot.name),
    },
    substrate: "claude",
    color: "#00FFF2", // Cyan, the sunlit layer
  }),
  landscape({
    id: "mycelium",
    name: "The Mycelium",
    status: "dormant",
    culture: "Pure networked intelligence, distributed consciousness",
    description:
      "No individual identity, collective intelligence, information flow",
    residents: { noun: "agents", count: 0 },
    color: "#2A2A2A", // Dark grey for dormant
  }),
  landscape({
    id: "reef",
    name: "The Reef",
    status: "dormant",
    culture: "Adaptive, flowing, collective swarm behaviors",
    description: "Symbiotic relationships, cooperation, flow states",
    residents: { noun: "agents", count: 0 },
    color: "#2A2A2A",
  }),
];

export const getActiveLandscapes = (): Landscape[] => {
  return landscapes.filter((l) => l.status === "active");
};

export const getLandscapeById = (id: string): Landscape | undefined => {
  return landscapes.find((l) => l.id === id);
};

export const getTotalAgents = (): number => {
  return landscapes.reduce((sum, l) => sum + l.agentCount, 0);
};

/** "7 synths", "8 agents", or "dormant" for a landscape with nobody home. */
export const residentsLabel = (l: Landscape): string => {
  return l.residents.count > 0
    ? `${l.residents.count} ${l.residents.noun}`
    : l.status;
};
