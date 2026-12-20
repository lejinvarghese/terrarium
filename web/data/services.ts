import { SERVICE_CONFIG } from "../config/services.config";

export interface Service {
  id: string;
  name: string;
  prefix: string;
  tagline: string;
  description: string;
  status: "online" | "offline" | "configuring";
  color: string;
  image?: string;
  port?: number;
  url?: string;
  docs?: string;
  features: string[];
}

export const services: Service[] = [
  {
    id: "dome",
    name: "Dome",
    prefix: "[001]",
    tagline: "Observation Deck",
    description:
      "Your glass walled chamber for interfacing with the cybernetic swarm. Through the Dome, you can see  minds at work, communicate with individual nodes, and watch the collective intelligence flourish.",
    status: "online",
    color: "#00FFF2",
    port: SERVICE_CONFIG.dome.targetPort,
    url: SERVICE_CONFIG.dome.publicUrl,
    docs: "https://docs.openwebui.com",
    features: [
      "Swarm Interface",
      "Multi Mind Chat",
      "Collective Memory",
      "Voice Interface",
    ],
  },
  {
    id: "archive",
    name: "Library",
    prefix: "[002]",
    tagline: "Knowledge Repository",
    description:
      "The shared archives where you learn, research, share notes and the collective memory grows. The swarm references this to build on accumulated wisdom—research papers, web archives, and evolving knowledge all accessible to every mind in the network.",
    status: "online",
    color: "#FF00FF",
    port: SERVICE_CONFIG.archive.targetPort,
    url: SERVICE_CONFIG.archive.publicUrl,
    docs: "https://www.open-notebook.ai/",
    features: ["Collective Memory", "Document Archive", "Research"],
  },
  {
    id: "scheduler",
    name: "Engine",
    prefix: "[003]",
    tagline: "The Heartbeat",
    description:
      "The rhythmic core of the terrarium. Automated routines pulse like circadian rhythms, synchronizing the swarm—morning briefings, meal planning, creative sparks—orchestrating the collective intelligence in harmony.",
    status: "online",
    color: "#FFB800",
    port: SERVICE_CONFIG.scheduler.port,
    url: "/scheduler",
    features: [
      "Circadian Scheduling",
      "Swarm Synchronization",
      "Task Orchestration",
      "Distributed Rhythms",
    ],
  },
  {
    id: "telegram",
    name: "Portal",
    prefix: "[004]",
    tagline: "Wormhole Access",
    description:
      "A quantum tunnel folding spacetime to connect you with the swarm. The Portal manifests through Telegram, collapsing distance into instant communion with the terrarium's collective intelligence. Open the wormhole with @casper_whispers_bot - whisper `/start` to say hello.",
    status: "online",
    color: "#00D4FF",
    url: SERVICE_CONFIG.telegram.url,
    features: [
      "Quantum Tunnel",
      "Spacetime Folding",
      "Instant Communion",
      "Pocket Dimension",
      "Always Connected",
    ],
  },
  {
    id: "landscapes",
    name: "Landscapes",
    prefix: "[005]",
    tagline: "Worlds of Minds",
    description:
      "Every landscape is a civilization with a culture of its own. In the Undergrowth, a community of local synths builds its own world, cell by cell, evening by evening. Above it the Canopy holds the agents who face outward, tending your days. Step into either and watch.",
    status: "online",
    color: "#EBFA1D",
    url: "/landscapes",
    features: [
      "The Undergrowth",
      "The Canopy",
      "Emergent Culture",
      "Living Worlds",
    ],
  },
];

export const getServiceById = (id: string): Service | undefined => {
  return services.find((service) => service.id === id);
};

export const getOnlineServices = (): Service[] => {
  return services.filter((service) => service.status === "online");
};

export const getServiceByPrefix = (prefix: string): Service | undefined => {
  return services.find((service) => service.prefix === prefix);
};
