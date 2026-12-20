import { NextRequest, NextResponse } from "next/server";
import { isAuthenticated } from "@/utils/auth";
import { landscapeDbPath } from "@/utils/landscapes";
import Database from "better-sqlite3";

export const dynamic = "force-dynamic";

export async function GET(request: NextRequest, { params }: { params: { id: string } }) {
  const tag = `[landscapes/${params.id}/data]`;
  console.log(`${tag} Request received`);
  if (!isAuthenticated(request)) {
    console.log(`${tag} Not authenticated`);
    return NextResponse.json({ error: "Not authenticated" }, { status: 401 });
  }
  const dbPath = landscapeDbPath(params.id);
  if (!dbPath) {
    return NextResponse.json({ error: "Unknown landscape" }, { status: 404 });
  }
  try {
    console.log(`${tag} Connecting to DB...`);
    const db = new Database(dbPath, { readonly: true });
    console.log(`${tag} Connected to DB`, dbPath);

    // Agents
    const agents = db
      .prepare(
        `
      SELECT DISTINCT agent_id, agent_name
      FROM episodes
      ORDER BY agent_id
    `
      )
      .all();
    console.log(`${tag} Agents loaded:`, agents.length);

    // Messages
    const messages = db
      .prepare(
        `
      SELECT id, from_agent, from_name, to_agent, content, ts as timestamp
      FROM messages
      ORDER BY ts DESC
      LIMIT 100
    `
      )
      .all();

    // Journals
    const journals = db
      .prepare(
        `
      SELECT agent_id, day, summary
      FROM journal
      ORDER BY day DESC
      LIMIT 50
    `
      )
      .all();

    // Stats: Tool usage
    const toolStats = db
      .prepare(
        `
      SELECT tool_name, COUNT(*) as count
      FROM steps
      WHERE kind = 'tool'
      GROUP BY tool_name
      ORDER BY count DESC
    `
      )
      .all();

    // Counts cover every message; the list above is only the latest 100
    const messageTotal = (db.prepare("SELECT COUNT(*) AS n FROM messages").get() as { n: number })
      .n;
    const messagesBySender = db
      .prepare(
        `
      SELECT COALESCE(NULLIF(from_name, ''), from_agent) AS name, COUNT(*) AS count
      FROM messages
      GROUP BY name
      ORDER BY count DESC
    `
      )
      .all();

    // Cafe conversations: who spoke to whom, across every evening. The tables
    // only exist once the first evening has run.
    let cafeInteractions: { from: string; to: string; count: number }[] = [];
    try {
      const rows = db
        .prepare(
          `
        SELECT agent_id AS from_id, to_agent AS to_name, COUNT(*) AS count
        FROM cafe_posts
        WHERE kind = 'say' AND agent_id IS NOT NULL AND to_agent IS NOT NULL
        GROUP BY agent_id, to_agent
      `
        )
        .all() as { from_id: string; to_name: string; count: number }[];
      const idByName = new Map(
        (agents as { agent_id: string; agent_name: string }[]).map((a) => [
          a.agent_name.toLowerCase(),
          a.agent_id,
        ])
      );
      cafeInteractions = rows.flatMap((r) => {
        const to = idByName.get(r.to_name.toLowerCase());
        return to && to !== r.from_id ? [{ from: r.from_id, to, count: r.count }] : [];
      });
    } catch {
      // no cafe tables yet
    }

    db.close();
    console.log(`${tag} Returning success`);

    return NextResponse.json({
      agents,
      messages,
      journals,
      toolStats,
      messageTotal,
      messagesBySender,
      cafeInteractions,
    });
  } catch (error) {
    console.error("Error loading landscape data:", error);
    return NextResponse.json({ error: "Failed to load data" }, { status: 500 });
  }
}
