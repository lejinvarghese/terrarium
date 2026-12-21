import { NextResponse } from "next/server";
import { bots } from "@/data/bots";
import { readJsonl, DATA_DIR } from "@/utils/dataLogs";
import { taskOwner, taskScope } from "@/utils/scheduleParser";
import { readFile } from "fs/promises";
import { join } from "path";

export const dynamic = "force-dynamic";

type Count = { name: string; count: number };

const QDRANT_URL = process.env.QDRANT_URL || "http://localhost:6333";

const tally = (names: string[]): Count[] => {
  const counts = new Map<string, number>();
  names.forEach((n) => counts.set(n, (counts.get(n) || 0) + 1));
  return [...counts.entries()]
    .map(([name, count]) => ({ name, count }))
    .sort((a, b) => b.count - a.count);
};

/** Memories per Canopy agent. Only the agent tag is read, never the memory text. */
const memoriesByAgent = async (): Promise<{
  counts: Count[];
  since: string | null;
}> => {
  const nameOf = new Map(bots.map((b) => [b.id, b.name]));
  const names: string[] = [];
  let since: string | null = null;
  let offset: string | number | null = null;
  try {
    do {
      const res: Response = await fetch(
        `${QDRANT_URL}/collections/mem0/points/scroll`,
        {
          method: "POST",
          headers: { "content-type": "application/json" },
          body: JSON.stringify({
            limit: 500,
            offset,
            with_payload: { include: ["agent_id", "created_at"] },
            with_vector: false,
          }),
          cache: "no-store",
          signal: AbortSignal.timeout(4000),
        },
      );
      if (!res.ok) break;
      const { result } = await res.json();
      for (const p of result.points) {
        const name = nameOf.get(p.payload?.agent_id);
        if (!name) continue;
        names.push(name);
        const made = String(p.payload?.created_at || "").slice(0, 10);
        if (made && (!since || made < since)) since = made;
      }
      offset = result.next_page_offset ?? null;
    } while (offset !== null);
  } catch (e) {
    console.error("canopy stats: memory store unavailable", e);
  }
  return { counts: tally(names), since };
};

/** The earliest date (YYYY-MM-DD) in a log, so a short history can be labelled as one. */
const earliest = (rows: Record<string, any>[]): string | null =>
  rows.reduce<string | null>((min, r) => {
    const day = String(r.at || "").slice(0, 10);
    return day && (!min || day < min) ? day : min;
  }, null);

/** Task name -> scope, from the schedule. Housekeeping jobs belong to the system, not the Canopy. */
const scopesByTask = async (): Promise<Map<string, string>> => {
  try {
    const file = join(DATA_DIR, "..", "configs", "schedule.json");
    const { tasks } = JSON.parse(await readFile(file, "utf8"));
    return new Map(tasks.map((t: any) => [t.name, taskScope(t.command)]));
  } catch {
    return new Map();
  }
};

/** Aggregate counts for the Canopy dashboard. No user ids and no content. */
export async function GET() {
  const nameOf = new Map(bots.map((b) => [b.id, b.name]));
  // The live logs only began recently; the backfill files hold older history
  // recovered from CLI transcripts (see scripts/backfill_canopy_history.py).
  const [memories, liveRuns, oldRuns, liveActivity, oldActivity] =
    await Promise.all([
      memoriesByAgent(),
      readJsonl("scheduler_runs.jsonl"),
      readJsonl("scheduler_runs_backfill.jsonl"),
      readJsonl("agent_activity.jsonl"),
      readJsonl("agent_activity_backfill.jsonl"),
    ]);
  const scopes = await scopesByTask();
  // Only the Canopy's own runs: an agent's, or a group routine like the weekly reflection.
  const runs = [...oldRuns, ...liveRuns].filter(
    (r) => nameOf.has(r.agent) || (!r.agent && scopes.get(r.task) === "canopy"),
  );
  const activity = [...oldActivity, ...liveActivity];

  return NextResponse.json({
    memories: memories.counts,
    memoriesSince: memories.since,
    runsSince: earliest(runs),
    activitySince: earliest(activity),
    runs: tally(
      runs.map((r) => nameOf.get(r.agent) || taskOwner(r.task) || "Canopy"),
    ),
    // Only the scheduler records an outcome; a transcript cannot tell success from failure.
    runsOk: runs.filter((r) => r.ok === true).length,
    runsChecked: runs.filter((r) => typeof r.ok === "boolean").length,
    activity: tally(
      activity
        .map((a) => String(a.what || ""))
        .filter(Boolean)
        .map((w) => w.charAt(0).toUpperCase() + w.slice(1)),
    ),
  });
}
