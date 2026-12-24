import { domeEnabled } from "@/utils/features";
import { NextResponse } from "next/server";
import * as fs from "fs";
import * as path from "path";

interface ServiceConfig {
  port: number;
  targetUrl: string;
  title: string;
  serviceName: string;
}

interface Config {
  dome?: ServiceConfig;
  archive?: ServiceConfig;
  worldmonitor?: ServiceConfig;
  accessCodes: string[];
  cookieSecret: string;
  cookieMaxAge: number;
}

// Read at request time, never prerendered at build time
export const dynamic = "force-dynamic";

const PUBLIC_SERVICES = ["dome", "archive", "worldmonitor"] as const;

// Read config from centralized location
function getConfig(): Config | null {
  try {
    const configPath = path.join(
      process.cwd(),
      "..",
      "src",
      "authentication",
      "config.json",
    );
    const configData = fs.readFileSync(configPath, "utf-8");
    return JSON.parse(configData);
  } catch (error) {
    console.error("Failed to read config:", error);
    return null;
  }
}

export async function GET() {
  const config = getConfig();

  if (!config) {
    return NextResponse.json(
      { error: "Configuration not found" },
      { status: 500 },
    );
  }

  // Return public config (exclude sensitive data like accessCodes and cookieSecret)
  const services: Record<string, { port: number; targetPort: number | null }> =
    {};
  for (const name of PUBLIC_SERVICES) {
    if (name === "dome" && !domeEnabled()) continue;
    const service = config[name];
    if (!service) continue;
    const targetPort = parseInt(service.targetUrl.split(":").pop() || "", 10);
    services[name] = {
      port: service.port,
      targetPort: Number.isNaN(targetPort) ? null : targetPort,
    };
  }
  return NextResponse.json({ services });
}
