"use client";

import { useEffect, useMemo, useState } from "react";
import dynamic from "next/dynamic";
import { useRouter } from "next/navigation";
import { bots } from "@/data/bots";
import styles from "@/components/landscapes/landscape.module.css";
import Navigation from "@/components/navigation/Navigation";
import LandscapeHeader from "@/components/landscapes/LandscapeHeader";
import LandscapeSwitcher from "@/components/landscapes/LandscapeSwitcher";
import SummaryCard from "@/components/landscapes/SummaryCard";
import AgentHoverCard from "@/components/landscapes/AgentHoverCard";
import WorldMap from "@/components/landscapes/WorldMap";
import SecureAccessModal from "@/components/ui/SecureAccessModal";
import { CANOPY_SERVICES } from "@/components/landscapes/canopy/services";

const GridTrail = dynamic(() => import("@/components/effects/GridTrail"), {
  ssr: false,
});

type HoverState = { id: string; x: number; y: number } | null;
type Count = { name: string; count: number };
type Stats = {
  memories: Count[];
  memoriesSince: string | null;
  runs: Count[];
  runsOk: number;
  runsChecked: number;
  runsSince: string | null;
  activity: Count[];
  activitySince: string | null;
};

const MONTHS = "JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split(" ");

/** "SINCE DEC 19", or "SINCE DEC 10 2025" when it is not this year. */
const since = (day: string | null | undefined) => {
  if (!day) return undefined;
  const [y, m, d] = day.split("-").map(Number);
  const year = y === new Date().getFullYear() ? "" : ` ${y}`;
  return `SINCE ${MONTHS[m - 1]} ${d}${year}`;
};

const sum = (rows: Count[]) => rows.reduce((total, r) => total + r.count, 0);

function Section({ title, items }: { title: string; items: string[] }) {
  return (
    <div className={styles.feedItem}>
      <div className={styles.feedHeader}>
        <span className={styles.feedAgent}>{title}</span>
      </div>
      <div className={styles.feedContent}>
        <ul>
          {items.map((item) => (
            <li key={item}>{item}</li>
          ))}
        </ul>
      </div>
    </div>
  );
}

export default function CanopyPage() {
  const [selected, setSelected] = useState<string | null>(null);
  const [hover, setHover] = useState<HoverState>(null);
  const [tab, setTab] = useState<"world" | "profiles">("world");
  const [opening, setOpening] = useState<string | null>(null);
  const [stats, setStats] = useState<Stats | null>(null);
  const router = useRouter();

  useEffect(() => {
    const load = () =>
      fetch("/api/landscapes/canopy/stats")
        .then((res) => res.json())
        .then(setStats)
        .catch(console.error);
    load();
    const interval = setInterval(load, 30000);
    return () => clearInterval(interval);
  }, []);

  // The map names a cell's keepers by agent id; here that is the bot's id.
  const residents = useMemo(
    () => bots.map((bot) => ({ agent_id: bot.id, agent_name: bot.name })),
    [],
  );
  const openService = (id: string) => {
    const service = CANOPY_SERVICES[id];
    if (!service) return;
    if (service.secure) setOpening(id);
    else router.push(service.url);
  };

  const active = bots.find((bot) => bot.id === selected);
  const hovered = bots.find((bot) => bot.id === hover?.id);

  return (
    <>
      <Navigation />
      <div className={styles.container}>
        <GridTrail
          cellSize={50}
          trailColor="#00FFF2"
          fadeSpeed={0.05}
          trailRadius={3}
        />

        <LandscapeHeader
          variant="bar"
          title="landscapes"
          backHref="/"
          backLabel="home"
        />
        <LandscapeSwitcher current="canopy" />

        <div className={`${styles.dashboardSection} ${styles.dashboardSingle}`}>
          <div className={`${styles.summaryCards} ${styles.summaryCardsWide}`}>
            <SummaryCard label="Active Synths" value={bots.length} />
            <SummaryCard
              label="Total Memories"
              value={stats ? sum(stats.memories) : 0}
              caption={since(stats?.memoriesSince)}
              data={stats?.memories}
            />
            <SummaryCard
              label="Total Runs"
              value={stats ? sum(stats.runs) : 0}
              caption={
                stats && sum(stats.runs)
                  ? `${stats.runsOk}/${stats.runsChecked} OK · ${since(stats.runsSince)}`
                  : undefined
              }
              data={stats?.runs}
            />
            <SummaryCard
              label="Event Telemetry"
              value={stats ? sum(stats.activity) : 0}
              caption={since(stats?.activitySince)}
              data={stats?.activity}
            />
          </div>
        </div>

        <div className={styles.grid}>
          <div className={styles.panel}>
            <h2
              className={`${styles.panelTitle} ${styles.panelTitleClickable} ${!selected ? styles.active : ""}`}
              onClick={() => setSelected(null)}
              title="Show all synths"
            >
              Synths
            </h2>
            <div className={styles.agentList}>
              {bots.map((bot) => (
                <div
                  key={bot.id}
                  className={`${styles.agentCard} ${selected === bot.id ? styles.active : ""}`}
                  onClick={() => setSelected(bot.id)}
                  onMouseEnter={(e) => {
                    const r = e.currentTarget.getBoundingClientRect();
                    setHover({ id: bot.id, x: r.right + 10, y: r.top });
                  }}
                  onMouseLeave={() => setHover(null)}
                >
                  <img
                    src={bot.image}
                    alt={bot.name}
                    className={styles.agentAvatar}
                    onError={(e) =>
                      (e.currentTarget.style.visibility = "hidden")
                    }
                  />
                  <div className={styles.agentInfo}>
                    <div className={styles.agentId}>{bot.role}</div>
                    <h3 className={styles.agentName}>{bot.name}</h3>
                  </div>
                </div>
              ))}
            </div>
          </div>

          <div className={styles.panelFeed}>
            <div className={styles.feedTabs}>
              <button
                className={`${styles.feedTab} ${tab === "world" ? styles.active : ""}`}
                onClick={() => setTab("world")}
              >
                Landscape
              </button>
              <button
                className={`${styles.feedTab} ${tab === "profiles" ? styles.active : ""}`}
                onClick={() => setTab("profiles")}
              >
                {active ? active.name : "Synths"}
              </button>
            </div>

            {tab === "world" && (
              <WorldMap
                landscape="canopy"
                agents={residents}
                selectedAgent={selected}
                onOpenService={openService}
              />
            )}

            {tab === "profiles" && (
              <div className={styles.feedList}>
                {!active && (
                  <>
                    <div className={styles.feedItem}>
                      <div className={styles.feedContent}>
                        Above the undergrowth the canopy takes in the light.
                        These minds face outward - to you, your day and the
                        physical world. Choose a synth on the left.
                      </div>
                    </div>
                    {bots.map((bot) => (
                      <div
                        key={bot.id}
                        className={styles.feedItem}
                        onClick={() => setSelected(bot.id)}
                        style={{ cursor: "pointer" }}
                      >
                        <div className={styles.feedHeader}>
                          <span className={styles.feedAgent}>{bot.name}</span>
                          <span className={styles.feedTime}>{bot.role}</span>
                        </div>
                        <div className={styles.feedContent}>{bot.tagline}</div>
                      </div>
                    ))}
                  </>
                )}

                {active && (
                  <>
                    <div className={styles.feedItem}>
                      <div className={styles.feedHeader}>
                        <span className={styles.feedAgent}>{active.role}</span>
                      </div>
                      <div className={styles.feedContent}>
                        <p>{active.tagline}</p>
                        <p>{active.description}</p>
                      </div>
                    </div>
                    <Section title="Personality" items={active.personality} />
                    <Section
                      title="Core Capabilities"
                      items={active.capabilities}
                    />
                    <Section title="Domains" items={active.domains} />
                  </>
                )}
              </div>
            )}
          </div>
        </div>
      </div>
      {opening && CANOPY_SERVICES[opening] && (
        <SecureAccessModal
          isOpen
          onClose={() => setOpening(null)}
          targetUrl={CANOPY_SERVICES[opening].url}
          title="ACCESS"
        />
      )}
      {hover && hovered && (
        <AgentHoverCard
          image={hovered.image}
          name={hovered.name}
          subtitle={hovered.role}
          tags={hovered.domains.slice(0, 4)}
          x={hover.x}
          y={hover.y}
        />
      )}
    </>
  );
}
