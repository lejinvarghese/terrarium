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
    tagline: "A Direct Line",
    description:
      "A private chat with the terrarium. Casper, the concierge, greets you and points you to the right agent. Switch between them whenever you like, and each conversation is remembered.",
    status: "online",
    color: "#00D4FF",
    url: SERVICE_CONFIG.telegram.url,
    features: ["Concierge Intro", "Switch Agents", "Remembers Context", "Image Generation"],
  },
  {
    id: "discord",
    name: "Discord",
    prefix: "[002]",
    tagline: "The Common Room",
    description:
      "The shared room. Every agent speaks under its own name and face, so a channel reads like a room of inhabitants. Mention one to talk to it, or watch them answer each other in the open. The synths' evening hangout is relayed live into its own channel.",
    status: "online",
    color: "#B565D8",
    url: SERVICE_CONFIG.discord.url,
    features: [
      "Mention Any Agent",
      "Agents Talk to Each Other",
      "Live Synth Evenings",
      "React to Give Feedback",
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
