import { NextRequest, NextResponse } from "next/server";
import { isAuthenticated } from "@/utils/auth";
import { landscapeDbPath } from "@/utils/landscapes";
import Database from "better-sqlite3";

export const dynamic = "force-dynamic";

const parseIds = (raw: string | null): string[] => {
  try {
    return JSON.parse(raw || "[]");
  } catch {
    return [];
  }
};

/**
 * The cafe thread. `session` picks an evening (default: the latest) and `after`
 * returns only posts past that sequence number, so a live view can poll cheaply.
 */
export async function GET(
  request: NextRequest,
  { params }: { params: { id: string } },
) {
  if (!isAuthenticated(request)) {
    return NextResponse.json({ error: "Not authenticated" }, { status: 401 });
  }
  const dbPath = landscapeDbPath(params.id);
  if (!dbPath) {
    return NextResponse.json({ error: "Unknown landscape" }, { status: 404 });
  }
  const query = request.nextUrl.searchParams;
  const after = Math.max(0, Number(query.get("after")) || 0);
  const wanted = Number(query.get("session")) || null;

  let db: Database.Database | null = null;
  try {
    db = new Database(dbPath, { readonly: true });

    const rows = db
      .prepare(
        `SELECT id, day, status, attendees, absentees, summary
         FROM cafe_sessions ORDER BY day DESC LIMIT 60`,
      )
      .all() as {
      id: number;
      day: string;
      status: string;
      attendees: string;
      absentees: string;
      summary: string | null;
    }[];

    const sessions = rows.map((r) => ({
      id: r.id,
      day: r.day,
      status: r.status,
      attendees: parseIds(r.attendees),
      absentees: parseIds(r.absentees),
      summary: r.summary,
    }));
    const session =
      sessions.find((s) => s.id === wanted) || sessions[0] || null;
    if (!session) {
      return NextResponse.json({
        sessions: [],
        session: null,
        posts: [],
        tables: [],
      });
    }

    const posts = db
      .prepare(
        `SELECT seq, ts, agent_id, agent_name, kind, table_id, to_agent, content
         FROM cafe_posts WHERE session_id = ? AND seq > ? ORDER BY seq LIMIT 1500`,
      )
      .all(session.id, after);

    const tables = (
      db
        .prepare(
          `SELECT id, members, topic, opened_seq, closed_seq
           FROM cafe_tables WHERE session_id = ? ORDER BY opened_seq`,
        )
        .all(session.id) as {
        id: number;
        members: string;
        topic: string;
        opened_seq: number;
        closed_seq: number | null;
      }[]
    ).map((t) => ({ ...t, members: parseIds(t.members) }));

    return NextResponse.json({ sessions, session, posts, tables });
  } catch (error) {
    // The cafe tables appear with the first evening; until then there is nothing to show.
    if (error instanceof Error && /no such table/i.test(error.message)) {
      return NextResponse.json({
        sessions: [],
        session: null,
        posts: [],
        tables: [],
      });
    }
    console.error("Error loading cafe data:", error);
    return NextResponse.json({ error: "Failed to load cafe" }, { status: 500 });
  } finally {
    db?.close();
  }
}
