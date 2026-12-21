"use client";

import { useEffect, useMemo, useState } from "react";
import SchedulerCalendar, {
  ScheduledTask,
  getBotFromTaskName,
  taskRunsOnDate,
} from "./SchedulerCalendar";
import { taskOwner } from "@/utils/scheduleParser";
import landscape from "../landscape.module.css";
import styles from "./EngineView.module.css";

interface Routine extends ScheduledTask {
  description: string;
  scope: "canopy" | "system";
  lastLogged: { at: string; ok: boolean | null; seconds: number | null } | null;
}

/** "in 3h 20m" for a future time, "2h ago" for a past one. */
const relative = (iso: string) => {
  const mins = Math.round((new Date(iso).getTime() - Date.now()) / 60000);
  const abs = Math.abs(mins);
  const span =
    abs < 1
      ? "< 1 min"
      : abs < 60
        ? `${abs}m`
        : abs < 24 * 60
          ? `${Math.floor(abs / 60)}h ${abs % 60}m`
          : `${Math.floor(abs / 1440)}d ${Math.floor((abs % 1440) / 60)}h`;
  return mins >= 0 ? `in ${span}` : `${span} ago`;
};

const cleanName = (name: string) => name.replace(/^.*?\s+-\s+/, "");

/** The engine room: every routine the agents run on a schedule, and when it next fires. */
export default function EngineView({
  scope,
}: {
  /** "canopy": the agents' routines. "system": the engine's own housekeeping. */
  scope: "canopy" | "system";
}) {
  const [routines, setRoutines] = useState<Routine[]>([]);
  const [loaded, setLoaded] = useState(false);
  const [date, setDate] = useState<Date | null>(null);

  useEffect(() => {
    fetch("/api/schedule")
      .then((res) => res.json())
      .then((data) =>
        setRoutines(
          (data.tasks || []).filter((t: Routine) => t.scope === scope),
        ),
      )
      .catch(console.error)
      .finally(() => setLoaded(true));
  }, [scope]);

  const shown = useMemo(
    () => (date ? routines.filter((r) => taskRunsOnDate(r, date)) : routines),
    [routines, date],
  );
  const next = useMemo(
    () =>
      [...routines].sort(
        (a, b) => new Date(a.nextRun).getTime() - new Date(b.nextRun).getTime(),
      )[0],
    [routines],
  );

  if (!loaded) return <div className={styles.empty}>Loading the engine…</div>;

  return (
    <div className={styles.layout}>
      <div className={styles.summary}>
        <strong>{routines.length}</strong> routines
        {next && (
          <>
            {" · next: "}
            <strong>{cleanName(next.name)}</strong> {relative(next.nextRun)}
          </>
        )}
      </div>

      <SchedulerCalendar
        tasks={routines}
        onDateSelect={setDate}
        selectedDate={date}
      />

      <div>
        {date && (
          <div className={styles.filter}>
            <span>
              {date.toLocaleDateString("en-US", {
                weekday: "long",
                month: "short",
                day: "numeric",
              })}
            </span>
            <button className={styles.clear} onClick={() => setDate(null)}>
              Show all
            </button>
          </div>
        )}
        {shown.length === 0 && (
          <div className={styles.empty}>Nothing scheduled for this day.</div>
        )}
        {shown.map((routine) => {
          const bot = getBotFromTaskName(routine.name);
          const last = routine.lastLogged;
          return (
            <div key={routine.id} className={landscape.feedItem}>
              <div
                className={`${styles.routine} ${bot ? "" : styles.noAvatar}`}
              >
                {bot && (
                  <img
                    src={bot.image}
                    alt={bot.name}
                    className={styles.avatar}
                    onError={(e) =>
                      (e.currentTarget.style.visibility = "hidden")
                    }
                  />
                )}
                <div>
                  <div className={landscape.feedHeader}>
                    <span
                      className={landscape.feedAgent}
                      style={bot ? { color: bot.color } : undefined}
                    >
                      {bot
                        ? bot.name
                        : scope === "system"
                          ? "System"
                          : "All Agents"}
                    </span>
                    <span className={landscape.feedTime}>
                      {relative(routine.nextRun)}
                    </span>
                  </div>
                  <div className={landscape.feedContent}>
                    <strong>{cleanName(routine.name)}</strong>
                    <div>{routine.description}</div>
                  </div>
                  <div className={styles.meta}>
                    <span>
                      <b>{routine.humanReadable || routine.schedule}</b>
                    </span>
                    {last && (
                      <span>
                        last run <b>{relative(last.at)}</b>
                        {last.seconds != null && ` · ${last.seconds}s`}
                        {last.ok === true && (
                          <span className={styles.ok}> ✓</span>
                        )}
                        {last.ok === false && (
                          <span className={styles.failed}> ✗</span>
                        )}
                      </span>
                    )}
                  </div>
                </div>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
