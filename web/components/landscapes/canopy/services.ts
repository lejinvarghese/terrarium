import { SERVICE_CONFIG } from "@/config/services.config";

/** What a click on a Canopy cell opens. `secure` services ask for the access code first. */
export interface CanopyService {
  url: string;
  secure: boolean;
}

export const CANOPY_SERVICES: Record<string, CanopyService> = {
  dome: { url: SERVICE_CONFIG.dome.publicUrl, secure: true },
  archive: { url: SERVICE_CONFIG.archive.publicUrl, secure: true },
  scheduler: { url: "/scheduler", secure: false },
};
