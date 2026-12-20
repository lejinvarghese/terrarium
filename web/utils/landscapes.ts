/**
 * Server-side registry of the databases behind each landscape.
 *
 * Route handlers under app/api/landscapes/[id] resolve their SQLite files here,
 * so a landscape that is not listed is answered with a 404 instead of a path
 * built from request input.
 */
import { join } from "path";

interface LandscapeStores {
  /** World state: agents, messages, journals, the quarks, the map. */
  db: string[];
  /** Per-observation training log. */
  observations: string[];
}

const STORES = new Map<string, LandscapeStores>([
  [
    "undergrowth",
    {
      db: ["data", "incubator_lean.db"],
      observations: [
        "src",
        "landscapes",
        "undergrowth",
        "incubator",
        "observations.db",
      ],
    },
  ],
]);

/** Landscapes whose map is a generated file rather than a database. */
const WORLD_FILES = new Map<string, string[]>([
  ["canopy", ["src", "landscapes", "canopy", "world.json"]],
]);

const fromRepoRoot = (segments: string[]) =>
  join(process.cwd(), "..", ...segments);

/** Absolute path of a landscape's world database, or null for an unknown landscape. */
export function landscapeDbPath(id: string): string | null {
  const stores = STORES.get(id);
  return stores ? fromRepoRoot(stores.db) : null;
}

/** Absolute path of a landscape's observation log, or null for an unknown landscape. */
export function landscapeObservationsPath(id: string): string | null {
  const stores = STORES.get(id);
  return stores ? fromRepoRoot(stores.observations) : null;
}

/** Absolute path of a landscape's generated map file, or null if its map lives in a database. */
export function landscapeWorldFile(id: string): string | null {
  const file = WORLD_FILES.get(id);
  return file ? fromRepoRoot(file) : null;
}
