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
