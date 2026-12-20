import { NextRequest, NextResponse } from "next/server";
import { isAuthenticated } from "@/utils/auth";
import { landscapeObservationsPath } from "@/utils/landscapes";
import Database from "better-sqlite3";

// Mark route as dynamic
export const dynamic = "force-dynamic";

interface ObservationRow {
  id: number;
  agent_id: string;
  episode_id: string;
  timestamp: string;
  observation_text: string;
  action_code: string | null;
  outcome: string | null;
  reward: number;
  model_checkpoint: string;
}

export async function GET(
  request: NextRequest,
  { params }: { params: { id: string } },
) {
  if (!isAuthenticated(request)) {
    return NextResponse.json({ error: "Not authenticated" }, { status: 401 });
  }
  const dbPath = landscapeObservationsPath(params.id);
  if (!dbPath) {
    return NextResponse.json({ error: "Unknown landscape" }, { status: 404 });
  }
  try {
    const { searchParams } = new URL(request.url);
    const limit = parseInt(searchParams.get("limit") || "50");
    const agentId = searchParams.get("agent_id");

    const db = new Database(dbPath, { readonly: true });

    // Build query
    let query = `
      SELECT
        id,
        agent_id,
        episode_id,
        timestamp,
        observation_text,
        action_code,
        outcome,
        reward,
        model_checkpoint
      FROM observations
    `;

    const bindings: any[] = [];

    if (agentId) {
      query += " WHERE agent_id = ?";
      bindings.push(agentId);
    }

    query += " ORDER BY timestamp DESC LIMIT ?";
    bindings.push(limit);

    const stmt = db.prepare(query);
    const observations = stmt.all(...bindings) as ObservationRow[];

    // Also get agent list
    const agentsQuery = `
      SELECT DISTINCT agent_id
      FROM observations
      ORDER BY agent_id
    `;
    const agents = db.prepare(agentsQuery).all() as { agent_id: string }[];

    // Calculate daily average rewards
    const dailyAveragesQuery = `
      SELECT
        DATE(timestamp) as date,
        AVG(reward) as avgReward,
        COUNT(*) as count
      FROM observations
      ${agentId ? "WHERE agent_id = ?" : ""}
      GROUP BY DATE(timestamp)
      ORDER BY date ASC
    `;
    const dailyAveragesStmt = db.prepare(dailyAveragesQuery);
    const dailyAverages = (
      agentId ? dailyAveragesStmt.all(agentId) : dailyAveragesStmt.all()
    ) as {
      date: string;
      avgReward: number;
      count: number;
    }[];

    db.close();

    return NextResponse.json({
      observations: observations.map((obs) => ({
        id: obs.id,
        agentId: obs.agent_id,
        episodeId: obs.episode_id,
        timestamp: obs.timestamp,
        observationText: obs.observation_text,
        actionCode: obs.action_code,
        outcome: obs.outcome,
        reward: obs.reward,
        modelCheckpoint: obs.model_checkpoint,
      })),
      agents: agents.map((a) => a.agent_id),
      dailyAverages: dailyAverages.map((avg) => ({
        date: avg.date,
        avgReward: avg.avgReward,
        count: avg.count,
      })),
    });
  } catch (error) {
    console.error("Error loading landscape logs:", error);
    return NextResponse.json(
      {
        error: "Failed to load logs",
        details: error instanceof Error ? error.message : "Unknown error",
      },
      { status: 500 },
    );
  }
}
