"use client";

import React, {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { useVisiblePolling } from "@/hooks/useVisiblePolling";
import { NODE_COLORS } from "@/components/visualizations/NetworkGraph";
import styles from "./WorldMap.module.css";

interface Agent {
  agent_id: string;
  agent_name: string;
}
interface Cell {
  q: number;
  r: number;
  district: number;
  status: "wild" | "rising" | "built" | "dormant";
  name: string | null;
  kind: string | null;
  purpose: string | null;
  blurb: string | null;
  image: string | null;
  founders: string[];
  founded: string | null;
  /** The substation a click opens, for landscapes whose cells are services. */
  service?: string | null;
  /** What walking the map has left here, for landscapes whose synths visit. */
  visits?: {
    recent: number;
    regulars: { agent: string; n: number }[];
    here: string[];
    guestbook: { agent: string; day: string; trace: string }[];
  };
}
interface Vote {
  agent: string;
  vote: "aye" | "nay";
  reason: string;
}
interface Proposal {
  id: number;
  day: string;
  proposer: string;
  name: string;
  kind: string;
  purpose: string;
  votes: Vote[];
  outcome: "carried" | "rejected" | "void";
}
interface District {
  id: number;
  name: string;
}
export type CellTab = "messages" | "journals" | "cafe";

// What the map says about itself, per landscape.
const COPY: Record<
  string,
  { frontier: string; remote: string; council: boolean; founding: string }
> = {
  undergrowth: {
    frontier: "Next to settled cells. The synths can vote to build here.",
    remote: "Out of reach until its neighbours are built.",
    council: true,
    founding: "founding cell",
  },
  canopy: {
    frontier:
      "Open branches next to settled cells. A new place can be built here.",
    remote: "Out of reach until its neighbours are built.",
    council: false,
    founding: "built from the start",
  },
};

const SIZE = 34; // hex radius in map units
const POLL_MS = 30000;
const SQ3 = Math.sqrt(3);

// What each kind of cell looks like: a colour, and a small line glyph.
const KINDS: Record<string, { color: string; glyph: string }> = {
  social: { color: "#EBFA1D", glyph: "M-6 -5H6L4 6H-4Z M-3 -8V-5 M3 -8V-5" },
  comms: {
    color: "#00FFF2",
    glyph: "M0 7V-2 M-5 -2A5 5 0 0 1 5 -2 M-8 -4A8 8 0 0 1 8 -4",
  },
  archive: { color: "#B565D8", glyph: "M-6 -7H6V7H-6Z M-6 -2H6 M-6 3H6" },
  garden: { color: "#06D6A0", glyph: "M-6 6Q-6 -6 6 -6Q6 6 -6 6 M-6 6L2 -2" },
  grove: { color: "#5BE37D", glyph: "M0 -8L6 0H-6Z M0 -2L7 6H-7Z" },
  water: {
    color: "#6EA8FF",
    glyph: "M-8 -3Q-4 -7 0 -3T8 -3 M-8 3Q-4 -1 0 3T8 3",
  },
  workshop: { color: "#FF6B35", glyph: "M-7 7L3 -3 M0 -7H8V1H0Z" },
  lab: { color: "#FF4D8D", glyph: "M-2 -8V-2L-7 7H7L2 -2V-8 M-3 -8H3" },
  observatory: { color: "#8FA8FF", glyph: "M-7 5A7 7 0 0 1 7 5Z M3 -2L8 -8" },
  portal: {
    color: "#E040FB",
    glyph: "M0 -8A8 8 0 1 0 0.01 -8 M0 -3A3 3 0 1 0 0.01 -3",
  },
  sanctuary: { color: "#F2E2B8", glyph: "M0 -8L7 6H-7Z M0 0V3" },
  arena: { color: "#FFB020", glyph: "M-8 0L-4 -6H4L8 0L4 6H-4Z M-3 0H3" },
};
const FALLBACK = { color: "#9aa", glyph: "M-6 -6H6V6H-6Z" };

const EDGE_OF: Record<string, number> = {
  "1,0": 0,
  "0,1": 1,
  "-1,1": 2,
  "-1,0": 3,
  "0,-1": 4,
  "1,-1": 5,
};

const centre = (q: number, r: number) => ({
  x: SIZE * 1.5 * q,
  y: SIZE * SQ3 * (r + q / 2),
});
const corner = (cx: number, cy: number, i: number, s = SIZE) => {
  const a = (Math.PI / 3) * i;
  return [cx + s * Math.cos(a), cy + s * Math.sin(a)] as const;
};
const hexPoints = (cx: number, cy: number, s = SIZE) =>
  Array.from({ length: 6 }, (_, i) => corner(cx, cy, i, s).join(",")).join(" ");
const key = (q: number, r: number) => `${q},${r}`;
/** A cell's name in capitals, wrapped onto lines that fit inside the hexagon. */
const LINE_CHARS = 10;
const labelLines = (name: string): string[] => {
  const lines: string[] = [];
  for (const word of name.toUpperCase().split(/\s+/).filter(Boolean)) {
    const last = lines[lines.length - 1];
    if (last && last.length + 1 + word.length <= LINE_CHARS) {
      lines[lines.length - 1] = `${last} ${word}`;
    } else {
      lines.push(word);
    }
  }
  return lines.map((l) => (l.length > 12 ? `${l.slice(0, 11)}…` : l));
};

export default function WorldMap({
  landscape = "undergrowth",
  agents,
  selectedAgent,
  onOpenCell,
  onOpenService,
}: {
  landscape?: string;
  agents: Agent[];
  selectedAgent: string | null;
  onOpenCell?: (tab: CellTab) => void;
  onOpenService?: (service: string) => void;
}) {
  const copy = COPY[landscape] ?? COPY.undergrowth;
  const [cells, setCells] = useState<Cell[]>([]);
  const [districts, setDistricts] = useState<District[]>([]);
  const [proposals, setProposals] = useState<Proposal[]>([]);
  const [hover, setHover] = useState<Cell | null>(null);
  const [mouse, setMouse] = useState({ x: 0, y: 0 });
  const [zoom, setZoom] = useState({ k: 1, cx: 0.5, cy: 0.5 }); // cx, cy: view centre as fractions of the map
  const svgRef = useRef<SVGSVGElement | null>(null);
  const drag = useRef<{ x: number; y: number; moved: boolean } | null>(null);
  const [wide, setWide] = useState(false);

  // Only the newest request may update state, so a slow response for a previous
  // landscape cannot overwrite the current one.
  const requestSeq = useRef(0);
  const loadWorld = useCallback(async () => {
    const seq = ++requestSeq.current;
    try {
      const res = await fetch(`/api/landscapes/${landscape}/world`, {
        credentials: "same-origin",
      });
      if (!res.ok || seq !== requestSeq.current) return;
      const data = await res.json();
      if (seq !== requestSeq.current) return;
      setCells(data.cells || []);
      setDistricts(data.districts || []);
      setProposals(data.proposals || []);
    } catch {}
  }, [landscape]);
  useVisiblePolling(loadWorld, POLL_MS);

  const byKey = useMemo(
    () => new Map(cells.map((c) => [key(c.q, c.r), c])),
    [cells],
  );
  const agentColor = (id: string) => {
    const i = agents.findIndex((a) => a.agent_id === id);
    return NODE_COLORS[(i < 0 ? 0 : i) % NODE_COLORS.length];
  };
  const agentName = (id: string) =>
    agents.find((a) => a.agent_id === id)?.agent_name || id;
  const districtName = (id: number) =>
    districts.find((d) => d.id === id)?.name || `District ${id}`;

  const frontier = useMemo(() => {
    const open = new Set<string>();
    cells
      .filter((c) => c.status !== "wild")
      .forEach((c) =>
        Object.keys(EDGE_OF).forEach((d) => {
          const [dq, dr] = d.split(",").map(Number);
          const n = byKey.get(key(c.q + dq, c.r + dr));
          if (n && n.status === "wild") open.add(key(n.q, n.r));
        }),
      );
    return open;
  }, [cells, byKey]);

  const box = useMemo(() => {
    const pts = cells.map((c) => centre(c.q, c.r));
    if (!pts.length) return { x: 0, y: 0, w: 100, h: 100 };
    const xs = pts.map((p) => p.x);
    const ys = pts.map((p) => p.y);
    const pad = SIZE * 1.3;
    const x = Math.min(...xs) - pad;
    const y = Math.min(...ys) - pad;
    return {
      x,
      y,
      w: Math.max(...xs) + pad - x,
      h: Math.max(...ys) + pad - y,
    };
  }, [cells]);
  const vw = box.w / zoom.k;
  const vh = box.h / zoom.k;
  const vx = box.x + zoom.cx * box.w - vw / 2;
  const vy = box.y + zoom.cy * box.h - vh / 2;
  const view = `${vx} ${vy} ${vw} ${vh}`;

  const clampC = (c: number, k: number) => {
    const half = 0.5 / k;
    return Math.min(Math.max(c, half), 1 - half);
  };

  // Wheel zoom about the cursor. Registered natively so the page does not scroll with it.
  useEffect(() => {
    const el = svgRef.current;
    if (!el) return;
    const onWheel = (e: WheelEvent) => {
      e.preventDefault();
      const rect = el.getBoundingClientRect();
      const fx = (e.clientX - rect.left) / rect.width;
      const fy = (e.clientY - rect.top) / rect.height;
      setZoom((z) => {
        const k = Math.min(10, Math.max(1, z.k * Math.exp(-e.deltaY * 0.0018)));
        // keep the map point under the cursor where it is
        const px = z.cx + (fx - 0.5) / z.k;
        const py = z.cy + (fy - 0.5) / z.k;
        return {
          k,
          cx: clampC(px - (fx - 0.5) / k, k),
          cy: clampC(py - (fy - 0.5) / k, k),
        };
      });
    };
    el.addEventListener("wheel", onWheel, { passive: false });
    return () => el.removeEventListener("wheel", onWheel);
  }, [cells.length]);

  // Esc leaves fullscreen; the page behind does not scroll while it is open.
  useEffect(() => {
    if (!wide) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setWide(false);
    const overflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("keydown", onKey);
      document.body.style.overflow = overflow;
    };
  }, [wide]);

  const nudge = (factor: number) =>
    setZoom((z) => {
      const k = Math.min(10, Math.max(1, z.k * factor));
      return { k, cx: clampC(z.cx, k), cy: clampC(z.cy, k) };
    });

  const onPointerDown = (e: React.PointerEvent) => {
    drag.current = { x: e.clientX, y: e.clientY, moved: false };
  };
  const onPointerMove = (e: React.PointerEvent) => {
    setMouse({ x: e.clientX, y: e.clientY });
    const d = drag.current;
    const el = svgRef.current;
    if (!d || !el || zoom.k === 1) return;
    const dx = e.clientX - d.x;
    const dy = e.clientY - d.y;
    if (Math.abs(dx) + Math.abs(dy) > 3) d.moved = true;
    if (!d.moved) return;
    const rect = el.getBoundingClientRect();
    d.x = e.clientX;
    d.y = e.clientY;
    setZoom((z) => ({
      ...z,
      cx: clampC(z.cx - dx / rect.width / z.k, z.k),
      cy: clampC(z.cy - dy / rect.height / z.k, z.k),
    }));
  };
  const onPointerUp = () => {
    window.setTimeout(() => (drag.current = null), 0);
  };

  const borders = useMemo(() => {
    const lines: string[] = [];
    cells.forEach((c) => {
      const { x, y } = centre(c.q, c.r);
      Object.entries(EDGE_OF).forEach(([d, edge]) => {
        const [dq, dr] = d.split(",").map(Number);
        const n = byKey.get(key(c.q + dq, c.r + dr));
        if (n && n.district === c.district) return;
        const [ax, ay] = corner(x, y, edge);
        const [bx, by] = corner(x, y, edge + 1);
        lines.push(`M${ax} ${ay}L${bx} ${by}`);
      });
    });
    return lines.join("");
  }, [cells, byKey]);

  const links = useMemo(() => {
    const out: { id: string; d: string }[] = [];
    const placed = cells.filter((c) => c.status === "built");
    placed.forEach((c) =>
      [
        [1, 0],
        [0, 1],
        [-1, 1],
      ].forEach(([dq, dr]) => {
        const n = byKey.get(key(c.q + dq, c.r + dr));
        if (n && n.status === "built") {
          const a = centre(c.q, c.r);
          const b = centre(n.q, n.r);
          out.push({
            id: `${c.q},${c.r}-${n.q},${n.r}`,
            d: `M${a.x} ${a.y}L${b.x} ${b.y}`,
          });
        }
      }),
    );
    return out;
  }, [cells, byKey]);

  const builtCount = cells.filter((c) => c.status === "built").length;
  const risingCount = cells.filter((c) => c.status === "rising").length;

  const open = (c: Cell) => {
    if (c.status === "wild" || c.status === "dormant") return;
    if (c.service && onOpenService) return onOpenService(c.service);
    const tab: Record<string, CellTab> = {
      Intercom: "messages",
      Journals: "journals",
      Quarks: "cafe",
    };
    if (c.name && tab[c.name]) onOpenCell?.(tab[c.name]);
  };

  const shown = hover;
  // Placed only once a cell is hovered, so nothing here touches `window` while rendering on the server.
  const cardStyle = shown
    ? {
        left: Math.max(8, Math.min(mouse.x + 18, window.innerWidth - 330)),
        ...(mouse.y < window.innerHeight * 0.55
          ? { top: mouse.y + 14 }
          : { bottom: window.innerHeight - mouse.y + 14 }),
      }
    : undefined;
  return (
    <div className={`${styles.root} ${wide ? styles.wide : ""}`}>
      <div className={styles.bar}>
        <span className={styles.stat}>
          {builtCount} / {cells.length} CELLS BUILT
          {risingCount > 0 ? ` · ${risingCount} RISING` : ""}
        </span>
        <span className={styles.zoomBtns}>
          <button className={styles.btn} onClick={() => nudge(1 / 1.6)}>
            −
          </button>
          <button className={styles.btn} onClick={() => nudge(1.6)}>
            +
          </button>
          <button
            className={styles.btn}
            onClick={() => setZoom({ k: 1, cx: 0.5, cy: 0.5 })}
          >
            RESET
          </button>
        </span>
        <button className={styles.btn} onClick={() => setWide(!wide)}>
          {wide ? "CLOSE (ESC)" : "EXPAND"}
        </button>
      </div>

      <div className={styles.stage}>
        <svg
          ref={svgRef}
          viewBox={view}
          className={`${styles.svg} ${zoom.k > 1 ? styles.grab : ""}`}
          role="img"
          aria-label="Landscape map"
          onPointerDown={onPointerDown}
          onPointerMove={onPointerMove}
          onPointerUp={onPointerUp}
          onPointerLeave={onPointerUp}
        >
          <defs>
            {cells
              .filter((c) => c.image)
              .map((c) => {
                const { x, y } = centre(c.q, c.r);
                return (
                  <clipPath id={`clip-${c.q}-${c.r}`} key={key(c.q, c.r)}>
                    <polygon points={hexPoints(x, y, SIZE - 2)} />
                  </clipPath>
                );
              })}
          </defs>

          {cells.map((c) => {
            const { x, y } = centre(c.q, c.r);
            const kind = (c.kind && KINDS[c.kind]) || FALLBACK;
            const wild = c.status === "wild";
            const mine = selectedAgent && c.founders.includes(selectedAgent);
            return (
              <g
                key={key(c.q, c.r)}
                className={`${styles.cell} ${wild ? styles.wild : ""} ${
                  c.status === "rising" ? styles.rising : ""
                } ${c.status === "dormant" ? styles.dormant : ""} ${!wild && c.status !== "dormant" && (c.service || (c.name && ["Intercom", "Journals", "Quarks"].includes(c.name))) ? styles.link : ""}`}
                onMouseEnter={() => setHover(c)}
                onMouseLeave={() => setHover(null)}
                onClick={() => !drag.current?.moved && open(c)}
              >
                <polygon
                  points={hexPoints(x, y, SIZE - 1.5)}
                  className={
                    wild
                      ? frontier.has(key(c.q, c.r))
                        ? styles.edgeCell
                        : styles.wildCell
                      : styles.builtCell
                  }
                  style={
                    wild ? undefined : { stroke: kind.color, fill: kind.color }
                  }
                />
                {!wild && c.image && (
                  <image
                    href={c.image}
                    x={x - SIZE}
                    y={y - SIZE}
                    width={SIZE * 2}
                    height={SIZE * 2}
                    preserveAspectRatio="xMidYMid slice"
                    clipPath={`url(#clip-${c.q}-${c.r})`}
                    className={
                      c.status === "dormant" ? styles.dormantArt : undefined
                    }
                    opacity={
                      c.status === "rising"
                        ? 0.45
                        : c.status === "dormant"
                          ? 0.3
                          : 0.9
                    }
                  />
                )}
                {!wild && !c.image && (
                  <path
                    d={kind.glyph}
                    transform={`translate(${x} ${y - 4}) scale(1.5)`}
                    className={styles.glyph}
                    style={{ stroke: kind.color }}
                  />
                )}
                {!wild && (
                  <>
                    {c.image && (
                      <polygon
                        points={hexPoints(x, y, SIZE - 1.5)}
                        className={styles.labelDim}
                      />
                    )}
                    <text
                      x={x}
                      y={y}
                      className={styles.label}
                      style={{ fontSize: 4.6 / Math.sqrt(zoom.k) }}
                    >
                      {labelLines(c.name || "").map((line, i, all) => (
                        <tspan
                          key={i}
                          x={x}
                          dy={
                            i === 0
                              ? `${0.35 - (all.length - 1) * 0.55}em`
                              : "1.1em"
                          }
                        >
                          {line}
                        </tspan>
                      ))}
                    </text>
                  </>
                )}
                {frontier.has(key(c.q, c.r)) && (
                  <path
                    d="M-3 0H3M0 -3V3"
                    transform={`translate(${x} ${y})`}
                    className={styles.plus}
                  />
                )}
                {mine && (
                  <polygon
                    points={hexPoints(x, y, SIZE + 1)}
                    className={styles.mine}
                    style={{ stroke: agentColor(selectedAgent as string) }}
                  />
                )}
              </g>
            );
          })}

          <path d={borders} className={styles.district} />
          {links.map((l) => (
            <path key={l.id} d={l.d} className={styles.flow} />
          ))}
        </svg>
      </div>

      {shown && (
        <div className={styles.card} style={cardStyle}>
          {shown.status !== "wild" ? (
            <>
              {shown.image && (
                // eslint-disable-next-line @next/next/no-img-element
                <img src={shown.image} alt="" className={styles.cardImg} />
              )}
              <div
                className={styles.cardName}
                style={{
                  color: (shown.kind && KINDS[shown.kind]?.color) || "#ebfa1d",
                }}
              >
                {shown.name}
              </div>
              <div className={styles.cardMeta}>
                {shown.kind} · {districtName(shown.district)}
                {shown.status === "rising" ? " · rising" : ""}
                {shown.status === "dormant" ? " · dormant" : ""}
              </div>
              <div className={styles.cardText}>{shown.purpose}</div>
              {shown.blurb && (
                <div className={styles.cardDim}>{shown.blurb}</div>
              )}
              {shown.visits && shown.founded !== "origin" && (
                <div className={styles.cardDim}>
                  {shown.visits.recent} visit
                  {shown.visits.recent === 1 ? "" : "s"} this month
                  {shown.visits.regulars.length > 0 &&
                    ` · regulars: ${shown.visits.regulars.map((r) => r.agent).join(", ")}`}
                  {shown.visits.here.length > 0 &&
                    ` · here today: ${shown.visits.here.join(", ")}`}
                </div>
              )}
              {shown.visits?.guestbook.map((g) => (
                <div key={`${g.day}-${g.agent}`} className={styles.cardDim}>
                  “{g.trace}” — {g.agent}, {g.day}
                </div>
              ))}
              <div className={styles.cardMeta}>
                {shown.founders.length > 0
                  ? shown.founders.map((f) => (
                      <span
                        key={f}
                        style={{ color: agentColor(f), marginRight: 8 }}
                      >
                        ● {agentName(f)}
                      </span>
                    ))
                  : copy.founding}
                {shown.founded && shown.founded !== "origin"
                  ? ` · ${shown.founded}`
                  : ""}
              </div>
            </>
          ) : (
            <>
              <div className={styles.cardName} style={{ color: "#ebfa1d" }}>
                {frontier.has(key(shown.q, shown.r))
                  ? "Open ground"
                  : "Unclaimed"}
              </div>
              <div className={styles.cardMeta}>
                {districtName(shown.district)}
              </div>
              <div className={styles.cardText}>
                {frontier.has(key(shown.q, shown.r))
                  ? copy.frontier
                  : copy.remote}
              </div>
            </>
          )}
        </div>
      )}

      {copy.council && (
        <div className={styles.motions}>
          <div className={styles.motionsTitle}>COUNCIL MOTIONS</div>
          {proposals.length === 0 && (
            <div className={styles.cardDim}>
              No motions yet. The synths table one at the end of each evening at
              Quarks.
            </div>
          )}
          {proposals.map((p) => {
            const ayes = p.votes.filter((v) => v.vote === "aye").length;
            return (
              <div key={p.id} className={styles.motion}>
                <span
                  className={
                    p.outcome === "carried" ? styles.carried : styles.rejected
                  }
                >
                  {p.outcome === "carried" ? "CARRIED" : "REJECTED"} {ayes}–
                  {p.votes.length - ayes}
                </span>
                <b> {p.name.toUpperCase()}</b>
                <span className={styles.cardDim}>
                  {" "}
                  · {agentName(p.proposer)} · {p.day}
                </span>
                <div className={styles.cardDim}>{p.purpose}</div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
