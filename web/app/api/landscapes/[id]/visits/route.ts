import { NextRequest, NextResponse } from "next/server";
import { landscapeDbPath } from "@/utils/landscapes";
import Database from "better-sqlite3";

export const dynamic = "force-dynamic";

const HOME = "home";

interface Row {
  agent_id: string;
  agent_name: string;
  place: string;
  day: string;
}

/**
 * Who walked where: every synth, every place, and how often, as the edges of a bipartite graph.
 * A synth's own home is not a place on the map, so it is counted on the synth instead.
 */
export async function GET(
  _request: NextRequest,
  { params }: { params: { id: string } },
) {
  const dbPath = landscapeDbPath(params.id);
  if (!dbPath) {
    return NextResponse.json({ error: "Unknown landscape" }, { status: 404 });
  }
  let db: Database.Database | null = null;
  try {
    db = new Database(dbPath, { readonly: true });
    const rows = db
      .prepare(
        `SELECT agent_id, agent_name, place, day FROM world_visits ORDER BY id`,
      )
      .all() as Row[];

    const agents = new Map<
      string,
      { id: string; name: string; home: number; walks: number }
    >();
    const edges = new Map<
      string,
      { agent: string; place: string; count: number; last: string }
    >();
    for (const r of rows) {
      const a = agents.get(r.agent_id) || {
        id: r.agent_id,
        name: r.agent_name,
        home: 0,
        walks: 0,
      };
      a.walks += 1;
      if (r.place === HOME) {
        a.home += 1;
      } else {
        const key = `${r.agent_id}|${r.place}`;
        const e = edges.get(key) || {
          agent: r.agent_id,
          place: r.place,
          count: 0,
          last: "",
        };
        e.count += 1;
        e.last = r.day;
        edges.set(key, e);
      }
      agents.set(r.agent_id, a);
    }

    const places = new Map<string, number>();
    for (const e of edges.values())
      places.set(e.place, (places.get(e.place) || 0) + e.count);

    let named: string[] = [];
    try {
      named = (
        db
          .prepare(`SELECT name FROM world_cells WHERE name IS NOT NULL`)
          .all() as {
          name: string;
        }[]
      ).map((c) => c.name);
    } catch {
      // a map written before cells had names
    }

    return NextResponse.json({
      agents: [...agents.values()],
      places: [...places.entries()]
        .map(([name, visits]) => ({ name, visits }))
        .sort((a, b) => b.visits - a.visits),
      edges: [...edges.values()],
      neverVisited: named.filter((n) => !places.has(n)),
      total: rows.length,
    });
  } catch (error) {
    if (error instanceof Error && /no such table/i.test(error.message)) {
      return NextResponse.json({
        agents: [],
        places: [],
        edges: [],
        neverVisited: [],
        total: 0,
      });
    }
    throw error;
  } finally {
    db?.close();
  }
}
