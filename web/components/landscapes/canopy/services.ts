import { SERVICE_CONFIG } from "@/config/services.config";

/** What a click on a Canopy cell opens. `secure` services ask for the access code first. */
export interface CanopyService {
  url: string;
  secure: boolean;
  /** Opens a tab of the Canopy page itself instead of navigating away. */
  tab?: "engine";
}

export const CANOPY_SERVICES: Record<string, CanopyService> = {
  dome: { url: SERVICE_CONFIG.dome.publicUrl, secure: true },
  archive: { url: SERVICE_CONFIG.archive.publicUrl, secure: true },
  scheduler: {
    url: "/landscapes/canopy?tab=engine",
    secure: false,
    tab: "engine",
  },
};
