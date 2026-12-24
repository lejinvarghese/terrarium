/**
 * Optional features, switched in the repo's root .env: the same file `dev up` reads, so the
 * backend and the web app always agree. The file is read on every call, so a change shows
 * up without a rebuild; the process environment is only the fallback.
 */
import { readFileSync } from "fs";
import { join } from "path";

const ON = new Set(["1", "true", "yes", "on"]);

function fromEnvFile(name: string): string | undefined {
  try {
    const text = readFileSync(join(process.cwd(), "..", ".env"), "utf-8");
    let value: string | undefined;
    for (const line of text.split("\n")) {
      const match = line.match(/^\s*([A-Za-z_][A-Za-z0-9_]*)=(.*)$/);
      if (match && match[1] === name) {
        value = match[2].trim().replace(/^(['"])(.*)\1$/, "$2");
      }
    }
    return value;
  } catch {
    return undefined;
  }
}

/** Off unless the feature is explicitly turned on. */
export function featureEnabled(name: string): boolean {
  const value = fromEnvFile(name) ?? process.env[name] ?? "";
  return ON.has(value.trim().toLowerCase());
}

/** Dome (Open WebUI): off by default; set DOME_ENABLED=true in .env to bring it back. */
export const domeEnabled = () => featureEnabled("DOME_ENABLED");
