/**
 * Canopy services the dashboard can start on demand.
 *
 * Each one is a fixed entry: nothing a visitor sends ever reaches a command line, and
 * starting is a detached, idempotent `docker compose up -d`, so it never holds up the
 * request, the scheduler or anything else.
 */
import { spawn } from "child_process";
import { join } from "path";

interface Launchable {
  /** Where its compose file lives, from the repo root. */
  dir: string[];
  /** Local port the app answers on once it is up. */
  port: number;
}

const LAUNCHABLE: Record<string, Launchable> = {
  worldmonitor: {
    dir: ["src", "landscapes", "canopy", "worldmonitor"],
    port: 3737,
  },
};

/** How long a start is assumed to be in progress before another may be tried. */
const START_WINDOW_MS = 3 * 60 * 1000;
const startedAt = new Map<string, number>();
const failed = new Map<string, string>();

export type ServiceState = "running" | "starting" | "stopped" | "error";

export const isLaunchable = (id: string) => id in LAUNCHABLE;

/** Up means it answers at all: any HTTP response, whatever the status. */
const answering = async (port: number) => {
  try {
    await fetch(`http://127.0.0.1:${port}/`, {
      signal: AbortSignal.timeout(3000),
      cache: "no-store",
    });
    return true;
  } catch {
    return false;
  }
};

export async function serviceState(id: string): Promise<ServiceState> {
  const service = LAUNCHABLE[id];
  if (await answering(service.port)) {
    startedAt.delete(id);
    failed.delete(id);
    return "running";
  }
  if (failed.has(id)) return "error";
  const started = startedAt.get(id);
  return started && Date.now() - started < START_WINDOW_MS
    ? "starting"
    : "stopped";
}

/** Begin starting a service, without waiting for it. Safe to call repeatedly. */
export async function startService(id: string): Promise<ServiceState> {
  const state = await serviceState(id);
  if (state === "running" || state === "starting") return state;

  const { dir } = LAUNCHABLE[id];
  failed.delete(id);
  startedAt.set(id, Date.now());
  const child = spawn("docker", ["compose", "up", "-d"], {
    cwd: join(process.cwd(), "..", ...dir),
    detached: true,
    stdio: "ignore",
  });
  child.on("error", (error) => {
    console.error(`canopy: could not start ${id}:`, error.message);
    startedAt.delete(id);
    failed.set(id, error.message);
  });
  child.unref();
  return "starting";
}
