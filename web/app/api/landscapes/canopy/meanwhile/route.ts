import { NextResponse } from "next/server";
import { promises as fs } from "fs";
import { homedir } from "os";
import { join } from "path";

export const dynamic = "force-dynamic";

const CACHE = join(homedir(), ".cache", "meanwhile", "headlines.json");

/**
 * The headlines Meanwhile last gathered, read straight from its own cache. Read-only:
 * Meanwhile itself is untouched, and an empty list just means it has not run yet.
 */
export async function GET() {
  try {
    const cache = JSON.parse(await fs.readFile(CACHE, "utf8"));
    const items = (cache.items || [])
      .slice(0, 40)
      .map((i: any) => ({ text: i.text, domain: i.domain, kind: i.kind }));
    const at = cache.at ? new Date(cache.at * 1000).toISOString() : null;
    return NextResponse.json({ at, places: cache.places || [], items });
  } catch {
    return NextResponse.json({ at: null, places: [], items: [] });
  }
}
