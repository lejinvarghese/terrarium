import { NextResponse } from "next/server";
import { readFile } from "fs/promises";
import { join } from "path";
import { readJsonl } from "@/utils/dataLogs";
import {
  parseSchedule,
  getServiceFromTaskName,
  calculateLastRun,
  taskScope,
} from "@/utils/scheduleParser";

// Next and last runs are relative to now, so this must not be prerendered at build time.
export const dynamic = "force-dynamic";

export async function GET() {
  try {
    // Read from single source of truth in configs/
    const schedulePath = join(process.cwd(), "..", "configs", "schedule.json");
    const scheduleContent = await readFile(schedulePath, "utf-8");
    const scheduleData = JSON.parse(scheduleContent);

    // The newest run the engine actually logged for each task (live log plus backfill).
    const logged = new Map<string, Record<string, any>>();
    const runs = [
      ...(await readJsonl("scheduler_runs_backfill.jsonl")),
      ...(await readJsonl("scheduler_runs.jsonl")),
    ];
    for (const run of runs) {
      const seen = logged.get(run.task);
      if (!seen || run.at >= seen.at) logged.set(run.task, run);
    }

    const tasks = scheduleData.tasks.map((task: any, index: number) => {
      const scheduleInfo = parseSchedule(task.schedule);

      return {
        id: `task-${index + 1}`,
        name: task.name,
        description: task.description,
        schedule: task.schedule,
        cronExpression: scheduleInfo.cronExpression,
        humanReadable: scheduleInfo.humanReadable,
        nextRun: scheduleInfo.nextRun.toISOString(),
        lastRun: calculateLastRun(
          scheduleInfo.nextRun,
          task.schedule,
        ).toISOString(),
        status: "active" as const,
        service: getServiceFromTaskName(task.name),
        command: task.command,
        scope: taskScope(task.command),
        lastLogged: logged.has(task.name)
          ? {
              at: logged.get(task.name)!.at,
              ok: logged.get(task.name)!.ok ?? null,
              seconds: logged.get(task.name)!.seconds ?? null,
            }
          : null,
      };
    });

    return NextResponse.json({ tasks });
  } catch (error) {
    console.error("Error loading schedule:", error);
    return NextResponse.json(
      { error: "Failed to load schedule" },
      { status: 500 },
    );
  }
}
