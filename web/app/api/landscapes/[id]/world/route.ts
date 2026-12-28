import { NextRequest, NextResponse } from "next/server";
import { landscapeDbPath, landscapeWorldFile } from "@/utils/landscapes";
import { readFile } from "fs/promises";
import Database from "better-sqlite3";
import { domeEnabled } from "@/utils/features";

export const dynamic = "force-dynamic";

interface ServiceCell {
  service?: string | null;
  status?: string;
}

/** A cell whose service is switched off stays on the map, dormant and not clickable. */
const withFeatureState = (world: { cells?: ServiceCell[] }) => {
  if (!domeEnabled()) {
    for (const cell of world.cells || []) {
      if (cell.service === "dome") cell.status = "dormant";
    }
  }
  return world;
};

const parseList = (raw: string | null): unknown[] => {
  try {
    return JSON.parse(raw || "[]");
  } catch {
    return [];
  }
};

const DORMANT_DAYS = 30;

interface Trace {
  agent: string;
  day: string;
  trace: string;
}
interface CellVisits {
  recent: number;
  regulars: { agent: string; n: number }[];
  here: string[];
  guestbook: Trace[];
}
interface MapCell {
  name: string | null;
  status: string;
  founded: string | null;
  visits?: CellVisits;
}

/**
 * What walking the map has left on each cell: recent visits, regulars, who is there today and
 * the latest guestbook lines. A built cell no one has visited for a month turns dormant. A map
 * written before visits existed has none of this, and is returned untouched.
 */
const withVisits = (db: Database.Database, cells: MapCell[]) => {
  let rows: { place: string; agent_name: string; day: string; trace: string }[];
  try {
    rows = db
      .prepare(
        `SELECT place, agent_name, day, trace FROM world_visits ORDER BY id`,
      )
      .all() as typeof rows;
  } catch (error) {
    if (error instanceof Error && /no such table/i.test(error.message)) return;
    throw error;
  }
  const today = new Date().toLocaleDateString("sv-SE");
  const since = new Date(
    Date.now() - DORMANT_DAYS * 86400000,
  ).toLocaleDateString("sv-SE");
  const byPlace = new Map<string, typeof rows>();
  for (const r of rows)
    byPlace.set(r.place, [...(byPlace.get(r.place) || []), r]);

  for (const cell of cells) {
    const visits = (cell.name && byPlace.get(cell.name)) || [];
    const tally = new Map<string, number>();
    for (const v of visits)
      tally.set(v.agent_name, (tally.get(v.agent_name) || 0) + 1);
    cell.visits = {
      recent: visits.filter((v) => v.day > since).length,
      regulars: [...tally.entries()]
        .sort((a, b) => b[1] - a[1])
        .slice(0, 3)
        .map(([agent, n]) => ({ agent, n })),
      here: [
        ...new Set(
          visits.filter((v) => v.day === today).map((v) => v.agent_name),
        ),
      ],
      guestbook: visits
        .filter((v) => v.trace)
        .slice(-3)
        .reverse()
        .map((v) => ({ agent: v.agent_name, day: v.day, trace: v.trace })),
    };
    const last = visits.length ? visits[visits.length - 1].day : "";
    const latest = last > (cell.founded || "") ? last : cell.founded || "";
    if (
      cell.status === "built" &&
      cell.founded &&
      cell.founded !== "origin" &&
      latest <= since
    ) {
      cell.status = "dormant";
    }
  }
};

/** The landscape map: every cell slot, the districts, and the council's recent motions. */
export async function GET(
  _request: NextRequest,
  { params }: { params: { id: string } },
) {
  // A landscape whose cells are services has its map in a generated file.
  const worldFile = landscapeWorldFile(params.id);
  if (worldFile) {
    try {
      return NextResponse.json(
        withFeatureState(JSON.parse(await readFile(worldFile, "utf-8"))),
      );
    } catch {
      return NextResponse.json({ cells: [], districts: [], proposals: [] });
    }
  }
  const dbPath = landscapeDbPath(params.id);
  if (!dbPath) {
    return NextResponse.json({ error: "Unknown landscape" }, { status: 404 });
  }

  let db: Database.Database | null = null;
  try {
    db = new Database(dbPath, { readonly: true });

    const cells = (
      db
        .prepare(
          `SELECT q, r, district, status, name, kind, purpose, blurb, image, founders, founded
           FROM world_cells ORDER BY district, q, r`,
        )
        .all() as { founders: string | null }[]
    ).map((c) => ({ ...c, founders: parseList(c.founders) }));
    withVisits(db, cells as unknown as MapCell[]);

    const districts = db
      .prepare(`SELECT id, name FROM world_districts ORDER BY id`)
      .all();

    const proposals = (
      db
        .prepare(
          `SELECT id, day, proposer, name, kind, purpose, blurb, votes, outcome, cell_q, cell_r
           FROM world_proposals ORDER BY id DESC LIMIT 12`,
        )
        .all() as { votes: string }[]
    ).map((p) => ({ ...p, votes: parseList(p.votes) }));

    return NextResponse.json({ cells, districts, proposals });
  } catch (error) {
    // The map appears once the world has been seeded; until then there is nothing to draw.
    if (error instanceof Error && /no such table/i.test(error.message)) {
      return NextResponse.json({ cells: [], districts: [], proposals: [] });
    }
    console.error("Error loading world:", error);
    return NextResponse.json(
      { error: "Failed to load world" },
      { status: 500 },
    );
  } finally {
    db?.close();
  }
}
