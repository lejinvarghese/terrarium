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
    id: "telegram",
    name: "Telegram",
    prefix: "[001]",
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
    id: "discord",
    name: "Discord",
    prefix: "[002]",
    tagline: "Open Doors",
    description:
      "The same swarm, in the open. On Discord every agent has a seat in the server: mention one to bring it into the conversation, or sit in on the synths' evening at Quarks as it happens.",
    status: "online",
    color: "#B565D8",
    url: SERVICE_CONFIG.discord.url,
    features: [
      "Mention an Agent",
      "Live Quarks Evenings",
      "Threads Per Channel",
      "Always Connected",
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
