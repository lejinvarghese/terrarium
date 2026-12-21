"use client";

import React, {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import CafeScene, { ScenePerson } from "./CafeScene";
import { NODE_COLORS } from "@/components/visualizations/NetworkGraph";
import styles from "./CafeView.module.css";

interface Agent {
  agent_id: string;
  agent_name: string;
}
interface Post {
  seq: number;
  ts: string;
  agent_id: string | null;
  agent_name: string;
  kind: "say" | "system" | "game" | "digest";
  table_id: number | null;
  to_agent: string | null;
  content: string;
}
interface Table {
  id: number;
  members: string[];
  topic: string;
  opened_seq: number;
  closed_seq: number | null;
}
interface Session {
  id: number;
  day: string;
  started_at: string | null;
  status: string;
  attendees: string[];
  absentees: string[];
  summary: string | null;
}

// "2026-12-20 · 18:28": the evening's date plus the minute it actually opened
const sessionLabel = (s: Session) => {
  const time = s.started_at?.match(/T(\d{2}:\d{2})/)?.[1];
  return time ? `${s.day} · ${time}` : s.day;
};

const SPEEDS = [1, 2, 4];
const POLL_MS = 4000;

const delayFor = (post: Post, speed: number) => {
  const base =
    post.kind === "say" ? 1700 + Math.min(post.content.length, 220) * 30 : 1300;
  return base / speed;
};

export default function CafeView({
  agents,
  selectedAgent,
}: {
  agents: Agent[];
  selectedAgent: string | null;
}) {
  const [sessions, setSessions] = useState<Session[]>([]);
  const [sessionId, setSessionId] = useState<number | null>(null);
  const [session, setSession] = useState<Session | null>(null);
  const [posts, setPosts] = useState<Post[]>([]);
  const [tables, setTables] = useState<Table[]>([]);
  const [cursor, setCursor] = useState(-1);
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState(1);
  const [loaded, setLoaded] = useState(false);
  const listRef = useRef<HTMLDivElement>(null);
  const followLive = useRef(false);

  const colorOf = useMemo(() => {
    const map: Record<string, string> = {};
    agents.forEach(
      (a, i) => (map[a.agent_id] = NODE_COLORS[i % NODE_COLORS.length]),
    );
    return map;
  }, [agents]);
  const nameOf = useMemo(
    () => Object.fromEntries(agents.map((a) => [a.agent_id, a.agent_name])),
    [agents],
  );

  // load an evening in full (used on first load and when switching evenings)
  const loadSession = useCallback(async (id: number | null) => {
    const res = await fetch(
      `/api/landscapes/undergrowth/cafe${id ? `?session=${id}` : ""}`,
    );
    const data = await res.json();
    setSessions(data.sessions || []);
    setSession(data.session || null);
    setPosts(data.posts || []);
    setTables(data.tables || []);
    setSessionId(data.session?.id ?? null);
    const live = data.session?.status === "running";
    followLive.current = live;
    // a finished evening opens on its last frame; a live one follows the room
    setCursor((data.posts?.length || 0) - 1);
    setPlaying(live);
    setLoaded(true);
  }, []);

  useEffect(() => {
    loadSession(null).catch(console.error);
  }, [loadSession]);

  // poll for new lines while the evening is still running
  useEffect(() => {
    if (!session || session.status !== "running") return;
    const timer = setInterval(async () => {
      const after = posts.length ? posts[posts.length - 1].seq : 0;
      try {
        const res = await fetch(
          `/api/landscapes/undergrowth/cafe?session=${session.id}&after=${after}`,
        );
        const data = await res.json();
        if (data.posts?.length) setPosts((prev) => [...prev, ...data.posts]);
        setTables(data.tables || []);
        if (data.session) setSession(data.session);
        if (data.sessions) setSessions(data.sessions);
      } catch (e) {
        console.error(e);
      }
    }, POLL_MS);
    return () => clearInterval(timer);
  }, [session, posts]);

  // playback: reveal one line at a time at conversational pace
  useEffect(() => {
    if (!playing || cursor >= posts.length - 1) return;
    const next = posts[cursor + 1];
    const timer = setTimeout(
      () => setCursor((c) => c + 1),
      delayFor(next, speed),
    );
    return () => clearTimeout(timer);
  }, [playing, cursor, posts, speed]);

  // reaching the end of a finished evening stops playback
  useEffect(() => {
    if (
      playing &&
      cursor >= posts.length - 1 &&
      session?.status !== "running"
    ) {
      setPlaying(false);
    }
  }, [playing, cursor, posts.length, session?.status]);

  useEffect(() => {
    listRef.current?.scrollTo({
      top: listRef.current.scrollHeight,
      behavior: "smooth",
    });
  }, [cursor]);

  const scene = useMemo(() => {
    const attendees = session?.attendees || [];
    const seqNow = cursor >= 0 ? posts[cursor].seq : 0;

    // each table keeps one slot (0/1) for as long as it is open
    const slotOf: Record<number, number> = {};
    const busyUntil: (number | null)[] = [-1, -1];
    for (const t of tables) {
      const slot = busyUntil.findIndex((u) => u !== null && u <= t.opened_seq);
      slotOf[t.id] = slot === -1 ? 0 : slot;
      busyUntil[slotOf[t.id]] = t.closed_seq ?? null;
    }
    const open = tables.filter(
      (t) =>
        seqNow > t.opened_seq &&
        (t.closed_seq === null || seqNow <= t.closed_seq),
    );

    const gone = new Set<string>();
    for (let i = 0; i <= cursor; i++) {
      const p = posts[i];
      if (p.agent_id === null && p.content.endsWith(" heads home.")) {
        const name = p.content.replace(" heads home.", "");
        const id = Object.keys(nameOf).find((k) => nameOf[k] === name);
        if (id) gone.add(id);
      }
    }

    const people: ScenePerson[] = attendees.map((id, seat) => {
      const table = open.find((t) => t.members.includes(id));
      return {
        id,
        name: nameOf[id] || id,
        color: colorOf[id] || "#EBFA1D",
        place:
          cursor < 0 || gone.has(id)
            ? "away"
            : table
              ? slotOf[table.id]
              : "bar",
        seat,
        tableSeat: table ? table.members.indexOf(id) : 0,
        tableSize: table ? table.members.length : 0,
      };
    });

    const busySlots = [false, false];
    open.forEach((t) => (busySlots[slotOf[t.id]] = true));

    const current = cursor >= 0 ? posts[cursor] : null;
    const hostPost = [...posts.slice(0, cursor + 1)]
      .reverse()
      .find((p) => p.agent_id === null);
    return {
      people,
      busySlots,
      speaker: current
        ? {
            id: `${current.seq}`,
            text: current.content,
            host: current.agent_id === null,
            agent: current.agent_id,
          }
        : null,
      hostLine: hostPost ? hostPost.content : null,
      gameOn: hostPost?.kind === "game" && cursor - posts.indexOf(hostPost) < 6,
    };
  }, [cursor, posts, tables, session, nameOf, colorOf]);

  const visible = posts.slice(0, cursor + 1);
  const live = session?.status === "running";
  const hud = session
    ? `${sessionLabel(session)} · ${session.attendees.length} PRESENT${
        session.absentees.length ? ` · ${session.absentees.length} AWAY` : ""
      }${session.status === "running" ? " · LIVE" : ""}`
    : "";
  const empty = !loaded
    ? "Loading…"
    : !session
      ? "No evening yet. Quarks opens daily around 18:00."
      : cursor < 0
        ? "The doors are about to open…"
        : null;

  return (
    <div className={styles.root}>
      <div className={styles.controls}>
        <select
          className={styles.select}
          value={sessionId ?? ""}
          onChange={(e) => loadSession(Number(e.target.value))}
        >
          {sessions.map((s) => (
            <option key={s.id} value={s.id}>
              {sessionLabel(s)}
              {s.status === "running" ? " · live" : ""}
            </option>
          ))}
        </select>
        {live && <span className={styles.live}>● live</span>}
        <button
          className={styles.btn}
          onClick={() => {
            if (cursor >= posts.length - 1 && !live) setCursor(-1);
            setPlaying((p) => !p || cursor >= posts.length - 1);
          }}
          disabled={!posts.length}
        >
          {playing
            ? "Pause"
            : cursor >= posts.length - 1 && !live
              ? "Replay"
              : "Play"}
        </button>
        <button
          className={styles.btn}
          onClick={() =>
            setSpeed((s) => SPEEDS[(SPEEDS.indexOf(s) + 1) % SPEEDS.length])
          }
        >
          {speed}×
        </button>
        <input
          className={styles.scrub}
          type="range"
          min={-1}
          max={Math.max(posts.length - 1, 0)}
          value={cursor}
          onChange={(e) => {
            setPlaying(false);
            setCursor(Number(e.target.value));
          }}
          disabled={!posts.length}
        />
      </div>

      <CafeScene
        people={scene.people}
        speaker={scene.speaker}
        hostLine={scene.hostLine}
        busySlots={scene.busySlots}
        gameOn={scene.gameOn}
        selectedAgent={selectedAgent}
        empty={empty}
        hud={hud}
      />

      {session && session.absentees.length > 0 && (
        <div className={styles.away}>
          Away tonight:{" "}
          {session.absentees.map((id) => nameOf[id] || id).join(", ")}
        </div>
      )}

      <div className={styles.thread} ref={listRef}>
        {visible.map((p) => (
          <div
            key={p.seq}
            className={`${styles.line} ${p.agent_id === null ? styles.hostLine : ""} ${
              p.table_id !== null ? styles.tableLine : ""
            }`}
            style={
              p.agent_id ? { borderLeftColor: colorOf[p.agent_id] } : undefined
            }
          >
            {p.agent_id !== null && (
              <span
                className={styles.who}
                style={{ color: colorOf[p.agent_id] }}
              >
                {p.agent_name}
                {p.table_id !== null && <em> · booth</em>}
              </span>
            )}
            {p.content}
          </div>
        ))}
        {cursor >= posts.length - 1 &&
          session?.summary &&
          session.status === "done" && (
            <div className={styles.summary}>📔 {session.summary}</div>
          )}
      </div>
    </div>
  );
}
