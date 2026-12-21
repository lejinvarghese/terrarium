import { SERVICE_CONFIG } from "@/config/services.config";

/** What a click on a Canopy cell opens. `secure` services ask for the access code first. */
export interface CanopyService {
  url: string;
  secure: boolean;
  /** Opens a tab of the Canopy page itself instead of navigating away. */
  tab?: "engine";
  /** Opens an in-page view over the map instead of navigating away. */
  view?: "meanwhile" | "jarvis";
  /** Started on demand when opened: the host brings it up, then the visitor follows the link. */
  launch?: boolean;
}

export const CANOPY_SERVICES: Record<string, CanopyService> = {
  dome: { url: SERVICE_CONFIG.dome.publicUrl, secure: true },
  archive: { url: SERVICE_CONFIG.archive.publicUrl, secure: true },
  worldmonitor: {
    url: SERVICE_CONFIG.worldmonitor.url,
    secure: true,
    launch: true,
  },
  meanwhile: { url: "", secure: false, view: "meanwhile" },
  jarvis: { url: "", secure: true, view: "jarvis" },
  scheduler: {
    url: "/landscapes/canopy?tab=engine",
    secure: false,
    tab: "engine",
  },
};
