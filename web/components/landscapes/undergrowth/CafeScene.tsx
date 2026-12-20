import React from "react";
import styles from "./CafeScene.module.css";

export interface ScenePerson {
  id: string;
  name: string;
  color: string;
  /** "bar", "away", or a table slot index */
  place: "bar" | "away" | number;
  /** index among tonight's attendees - fixes each person's stool */
  seat: number;
  /** position at their table, when seated at one */
  tableSeat: number;
  tableSize: number;
}

export interface SceneSpeech {
  /** unique per line, so a new line re-triggers the bubble */
  id: string;
  /** who is speaking; null for the host */
  agent: string | null;
  text: string;
  /** a post from the host rather than a person */
  host?: boolean;
}

interface Props {
  people: ScenePerson[];
  speaker: SceneSpeech | null;
  hostLine: string | null;
  busySlots: boolean[];
  gameOn: boolean;
  selectedAgent: string | null;
  empty: string | null;
  hud: string;
}

/*
 * Floor plan, drawn on a 2-unit grid in a 100 x 62 box. Hairline strokes, square
 * or chamfered corners only, light from above.
 */
const STOOLS = Array.from({ length: 8 }, (_, i) => ({
  x: 48 + i * 6,
  y: 18,
}));
const SLOTS = [
  { x: 42, y: 42 },
  { x: 70, y: 44 },
];
const SLOT_COLORS = ["#00FFF2", "#B565D8"];
const DOOR = { x: 50, y: 66 };
const TABLE_R = 5;
const SEAT_R = 8;
const SEAT_ANGLES: Record<number, number[]> = {
  1: [200],
  2: [180, 0],
  3: [180, 300, 60],
  4: [180, 0, 90, 270],
};

function positionOf(p: ScenePerson): { x: number; y: number } {
  if (p.place === "away") return DOOR;
  if (p.place === "bar") return STOOLS[p.seat % STOOLS.length];
  const slot = SLOTS[p.place];
  const angles = SEAT_ANGLES[Math.min(Math.max(p.tableSize, 1), 4)];
  const a = (angles[p.tableSeat % angles.length] * Math.PI) / 180;
  return { x: slot.x + SEAT_R * Math.cos(a), y: slot.y + SEAT_R * Math.sin(a) };
}

/** Rectangle with its corners cut at 45 degrees. */
const chamfer = (x: number, y: number, w: number, h: number, c: number) =>
  [
    [x + c, y],
    [x + w - c, y],
    [x + w, y + c],
    [x + w, y + h - c],
    [x + w - c, y + h],
    [x + c, y + h],
    [x, y + h - c],
    [x, y + c],
  ]
    .map((p) => p.join(","))
    .join(" ");

const octagon = (cx: number, cy: number, r: number) =>
  Array.from({ length: 8 }, (_, k) => {
    const a = ((22.5 + k * 45) * Math.PI) / 180;
    return `${(cx + r * Math.cos(a)).toFixed(2)},${(cy + r * Math.sin(a)).toFixed(2)}`;
  }).join(" ");

const HEX = "2.4,0 1.2,2.08 -1.2,2.08 -2.4,0 -1.2,-2.08 1.2,-2.08";

/** A beam of light from the ceiling: narrow at the top, widening to the floor. */
function Beam({
  id,
  x,
  top,
  bottom,
  spread,
  color,
}: {
  id: string;
  x: number;
  top: number;
  bottom: number;
  spread: number;
  color: string;
}) {
  return (
    <>
      <linearGradient id={id} x1="0" y1="0" x2="0" y2="1">
        <stop offset="0" stopColor={color} stopOpacity="0.28" />
        <stop offset="1" stopColor={color} stopOpacity="0" />
      </linearGradient>
      <polygon
        points={`${x - 0.6},${top} ${x + 0.6},${top} ${x + spread},${bottom} ${x - spread},${bottom}`}
        fill={`url(#${id})`}
        className={styles.beam}
      />
    </>
  );
}

export default function CafeScene({
  people,
  speaker,
  hostLine,
  busySlots,
  gameOn,
  selectedAgent,
  empty,
  hud,
}: Props) {
  const talking =
    speaker && !speaker.host
      ? people.find((p) => p.id === speaker.agent)
      : null;
  const bubbleAt = talking ? positionOf(talking) : null;
  // up near the bar there is no room above a speaker, so the bubble drops below
  const below = !!bubbleAt && bubbleAt.y < 26;

  return (
    <div>
      <div className={`${styles.wrap} ${gameOn ? styles.gameOn : ""}`}>
        <svg
          viewBox="0 0 100 62"
          className={styles.svg}
          preserveAspectRatio="xMidYMid meet"
        >
          <defs>
            <pattern
              id="floor"
              width="4"
              height="4"
              patternUnits="userSpaceOnUse"
            >
              <circle cx="2" cy="2" r="0.12" fill="rgba(255,255,255,0.09)" />
            </pattern>
            <radialGradient id="vignette" cx="50%" cy="45%" r="75%">
              <stop offset="0.5" stopColor="#000" stopOpacity="0" />
              <stop offset="1" stopColor="#000" stopOpacity="0.55" />
            </radialGradient>
            <filter id="glow" x="-40%" y="-40%" width="180%" height="180%">
              <feGaussianBlur stdDeviation="0.5" result="b" />
              <feMerge>
                <feMergeNode in="b" />
                <feMergeNode in="SourceGraphic" />
              </feMerge>
            </filter>
          </defs>

          <rect width="100" height="62" fill="url(#floor)" />

          {/* ceiling light beams */}
          <Beam
            id="beamBar"
            x={70}
            top={0}
            bottom={24}
            spread={22}
            color="#00FFF2"
          />
          <Beam
            id="beamArch"
            x={24}
            top={14}
            bottom={46}
            spread={17}
            color="#00FFF2"
          />
          <Beam
            id="beamPool"
            x={18}
            top={18}
            bottom={40}
            spread={13}
            color="#FF8A3D"
          />
          {SLOTS.map((s, i) => (
            <g key={i} opacity={busySlots[i] ? 1 : 0} className={styles.fade}>
              <Beam
                id={`beamBooth${i}`}
                x={s.x}
                top={s.y - 22}
                bottom={s.y + 8}
                spread={13}
                color={SLOT_COLORS[i]}
              />
            </g>
          ))}

          <rect width="100" height="62" fill="url(#vignette)" />

          {/* frame: corner brackets */}
          {[
            [2, 2, 1, 1],
            [98, 2, -1, 1],
            [2, 60, 1, -1],
            [98, 60, -1, -1],
          ].map(([x, y, sx, sy], i) => (
            <polyline
              key={i}
              points={`${x + sx * 5},${y} ${x},${y} ${x},${y + sy * 5}`}
              className={styles.bracket}
            />
          ))}
          <text x="4.5" y="4.6" className={styles.hud}>
            QUARKS
          </text>
          <text x="95.5" y="4.6" className={styles.hud} textAnchor="end">
            {hud}
          </text>

          {/* arch window onto the garden, as in the picture: teal glow, a tree in silhouette */}
          <g>
            <path
              d="M10,16 V8 A14,6.5 0 0 1 38,8 V16 Z"
              className={styles.archGlass}
            />
            <path
              d="M10,16 V8 A14,6.5 0 0 1 38,8 V16"
              className={styles.archFrame}
              filter="url(#glow)"
            />
            <path
              d="M24,16 V9 M24,12 L19.5,8.6 M24,10.6 L28.5,7 M21.4,9.9 L18,9 M26.8,8.8 L30,8.2 M24,9 L24,5.6"
              className={styles.tree}
            />
          </g>
          {/* wall sconces either side of the arch */}
          {[7, 41].map((x) => (
            <g key={x}>
              <circle cx={x} cy="11" r="2.2" className={styles.sconceHalo} />
              <rect
                x={x - 0.5}
                y="10"
                width="1"
                height="2"
                className={styles.sconce}
              />
            </g>
          ))}

          {/* bar: back shelf, counter, neon, stools */}
          <line x1="46" y1="8" x2="94" y2="8" className={styles.hair} />
          {Array.from({ length: 16 }, (_, i) => (
            <line
              key={i}
              x1={47 + i * 3}
              y1="6.2"
              x2={47 + i * 3}
              y2="8"
              className={styles.hairCyan}
            />
          ))}
          <polygon
            points={chamfer(46, 10, 48, 4, 1)}
            className={styles.solid}
          />
          <line
            x1="47"
            y1="14.8"
            x2="93"
            y2="14.8"
            className={styles.neon}
            filter="url(#glow)"
          />
          <text x="70" y="12.6" className={styles.tag}>
            BAR
          </text>
          {STOOLS.map((s, i) => (
            <rect
              key={i}
              x={s.x - 0.8}
              y={s.y - 0.8}
              width="1.6"
              height="1.6"
              className={styles.hair}
            />
          ))}
          <polygon
            points="70,6.4 71.2,8 70,9.6 68.8,8"
            className={styles.host}
          />

          {/* pendant lamps over the pool table */}
          {[11, 18, 25].map((x) => (
            <g key={x}>
              <line x1={x} y1="16" x2={x} y2="21" className={styles.cord} />
              <rect
                x={x - 1.3}
                y="21"
                width="2.6"
                height="1.2"
                className={styles.lamp}
                filter="url(#glow)"
              />
            </g>
          ))}

          {/* pool table */}
          <g transform="translate(-62 16)">
            <polygon
              points={chamfer(68, 8, 24, 14, 0.8)}
              className={styles.solid}
            />
            <rect
              x="69.6"
              y="9.6"
              width="20.8"
              height="10.8"
              className={`${styles.felt} ${styles.feltWarm}`}
            />
            {[
              [68.8, 8.8],
              [80, 8.4],
              [91.2, 8.8],
              [68.8, 21.2],
              [80, 21.6],
              [91.2, 21.2],
            ].map(([x, y], i) => (
              <rect
                key={i}
                x={x - 0.7}
                y={y - 0.7}
                width="1.4"
                height="1.4"
                className={styles.pocket}
              />
            ))}
            {[
              [83, 15, "#00FFF2"],
              [84.4, 14.2, "#B565D8"],
              [84.4, 15.8, "#FF6B35"],
              [85.8, 13.4, "#EBFA1D"],
              [85.8, 16.6, "#06D6A0"],
              [74, 15, "#fff"],
            ].map(([x, y, c], i) => (
              <circle
                key={i}
                cx={x as number}
                cy={y as number}
                r="0.7"
                className={styles.ball}
                stroke={c as string}
              />
            ))}
            <line x1="70" y1="15" x2="72.6" y2="15" className={styles.hair} />
            <text x="92" y="24.6" className={`${styles.tag} ${styles.tagEnd}`}>
              POOL
            </text>
          </g>

          {/* darts: wall plate, symmetric board, throw line */}
          <g>
            <polygon
              points={chamfer(90, 30, 8, 12, 1)}
              className={styles.plate}
            />
            <circle cx="94" cy="36" r="3" className={styles.hairPurple} />
            <circle cx="94" cy="36" r="1.9" className={styles.hairPurple} />
            <circle cx="94" cy="36" r="0.8" className={styles.hairPurple} />
            <line
              x1="94"
              y1="31.6"
              x2="94"
              y2="40.4"
              className={styles.hairPurple}
            />
            <line
              x1="89.6"
              y1="36"
              x2="98.4"
              y2="36"
              className={styles.hairPurple}
            />
            <g className={styles.dart}>
              <line
                x1="91.4"
                y1="34.4"
                x2="93.2"
                y2="35.4"
                className={styles.hairYellow}
              />
              <line
                x1="91.4"
                y1="37.6"
                x2="93.2"
                y2="36.6"
                className={styles.hairYellow}
              />
            </g>
            <line x1="80" y1="31" x2="80" y2="41" className={styles.dashed} />
            <text x="98" y="28.6" className={`${styles.tag} ${styles.tagEnd}`}>
              DARTS
            </text>
          </g>

          {/* banquettes along the side walls, as in the picture */}
          <g>
            {[40, 44.5, 49, 53.5].map((y) => (
              <rect
                key={`l${y}`}
                x="3.5"
                y={y}
                width="3.4"
                height="4"
                className={styles.solid}
              />
            ))}
            {[44, 48.5, 53].map((y) => (
              <rect
                key={`r${y}`}
                x="93.1"
                y={y}
                width="3.4"
                height="4"
                className={styles.solid}
              />
            ))}
          </g>

          {/* booths */}
          {SLOTS.map((s, i) => (
            <g key={i}>
              <polygon
                points={octagon(s.x, s.y, TABLE_R)}
                className={`${styles.booth} ${busySlots[i] ? styles.boothBusy : ""}`}
                style={{ stroke: SLOT_COLORS[i], fill: SLOT_COLORS[i] }}
                filter={busySlots[i] ? "url(#glow)" : undefined}
              />
              {[0, 90, 180, 270].map((a) => (
                <rect
                  key={a}
                  x={s.x + SEAT_R * Math.cos((a * Math.PI) / 180) - 0.7}
                  y={s.y + SEAT_R * Math.sin((a * Math.PI) / 180) - 0.7}
                  width="1.4"
                  height="1.4"
                  className={styles.hair}
                />
              ))}
              <text x={s.x} y={s.y + 13.6} className={styles.tag}>
                BOOTH {String(i + 1).padStart(2, "0")}
              </text>
            </g>
          ))}

          {/* entrance */}
          <polyline points="44,60 46,60" className={styles.bracket} />
          <polyline points="54,60 56,60" className={styles.bracket} />
          <text x="50" y="58.2" className={styles.tag}>
            ENTRANCE
          </text>

          {/* people */}
          {people.map((p) => {
            const pos = positionOf(p);
            const isTalking = talking?.id === p.id;
            const dim = selectedAgent && selectedAgent !== p.id;
            return (
              <g
                key={p.id}
                className={styles.person}
                style={{
                  transform: `translate(${pos.x}px, ${pos.y}px)`,
                  opacity: p.place === "away" ? 0 : dim ? 0.3 : 1,
                }}
              >
                {isTalking && (
                  <polygon
                    points={HEX}
                    fill="none"
                    stroke={p.color}
                    strokeWidth="0.3"
                    className={styles.pulse}
                  />
                )}
                <polygon
                  points={HEX}
                  fill="#07090a"
                  stroke={selectedAgent === p.id ? "#fff" : p.color}
                  strokeWidth="0.4"
                  filter={isTalking ? "url(#glow)" : undefined}
                />
                <circle r="0.55" fill={p.color} />
                <text
                  y={p.place === "bar" && p.seat % 2 ? 7 : 4.9}
                  className={styles.personName}
                  fill={isTalking ? "#fff" : "#9aa"}
                >
                  {p.name}
                </text>
              </g>
            );
          })}
        </svg>

        {speaker && bubbleAt && (
          <div
            key={speaker.id}
            className={`${styles.bubble} ${below ? styles.bubbleBelow : ""}`}
            style={{
              left: `${Math.min(Math.max(bubbleAt.x, 20), 80)}%`,
              top: `${((below ? bubbleAt.y + 9.5 : bubbleAt.y - 4) / 62) * 100}%`,
              borderLeftColor: talking ? talking.color : "#EBFA1D",
            }}
          >
            {speaker.text.length > 170
              ? `${speaker.text.slice(0, 167)}…`
              : speaker.text}
          </div>
        )}

        {empty && <div className={styles.empty}>{empty}</div>}
      </div>
      <div className={styles.hostLine}>
        {hostLine ? `QUARK · ${hostLine}` : "\u00a0"}
      </div>
    </div>
  );
}
