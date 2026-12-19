import { NextRequest, NextResponse } from "next/server";
import { isAuthenticated } from "@/utils/auth";
import { join } from "path";
import Database from "better-sqlite3";

export const dynamic = "force-dynamic";

export async function GET(request: NextRequest) {
  if (!isAuthenticated(request)) {
    return NextResponse.json({ error: "Not authenticated" }, { status: 401 });
  }
  try {
    const dbPath = join(process.cwd(), "..", "data", "incubator_lean.db");
    const db = new Database(dbPath, { readonly: true });

    // Agents
    const agents = db.prepare(`
      SELECT DISTINCT agent_id, agent_name
      FROM episodes
      ORDER BY agent_id
    `).all();

    // Messages
    const messages = db.prepare(`
      SELECT id, from_agent, from_name, to_agent, content, ts as timestamp
      FROM messages
      ORDER BY ts DESC
      LIMIT 100
    `).all();

    // Journals
    const journals = db.prepare(`
      SELECT id, agent_id, day, summary
      FROM journal
      ORDER BY day DESC, id DESC
      LIMIT 50
    `).all();

    // Stats: Tool usage
    const toolStats = db.prepare(`
      SELECT tool_name, COUNT(*) as count
      FROM steps
      WHERE kind = 'tool'
      GROUP BY tool_name
      ORDER BY count DESC
    `).all();

    db.close();

    return NextResponse.json({
      agents,
      messages,
      journals,
      toolStats,
    });
  } catch (error) {
    console.error("Error loading incubator data:", error);
    return NextResponse.json({ error: "Failed to load data" }, { status: 500 });
  }
}
