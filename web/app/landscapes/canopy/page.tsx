"use client";

import { useEffect, useMemo, useRef, useState } from "react";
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
import EngineView from "@/components/landscapes/engine/EngineView";
import ServiceLauncher from "@/components/landscapes/canopy/ServiceLauncher";
import MeanwhileView from "@/components/landscapes/canopy/MeanwhileView";
import JarvisView from "@/components/landscapes/canopy/JarvisView";

const GridTrail = dynamic(() => import("@/components/effects/GridTrail"), {
  ssr: false,
});

const LAUNCH_NAMES: Record<string, string> = { worldmonitor: "World Monitor" };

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

export default function CanopyPage() {
  const [selected, setSelected] = useState<string | null>(null);
  const [hover, setHover] = useState<HoverState>(null);
  const [opening, setOpening] = useState<string | null>(null);
  const [launching, setLaunching] = useState<string | null>(null);
  const [meanwhile, setMeanwhile] = useState(false);
  const [jarvis, setJarvis] = useState(false);
  const [authed, setAuthed] = useState(false);
  const popupRef = useRef<Window | null>(null);
  const [tab, setTab] = useState<"world" | "engine">("world");
  const [stats, setStats] = useState<Stats | null>(null);
  const router = useRouter();

  useEffect(() => {
    fetch("/api/auth/session")
      .then((res) => res.json())
      .then((data) => setAuthed(data.authenticated === true))
      .catch(() => setAuthed(false));
  }, []);

  // The retired /scheduler page redirects here with ?tab=engine.
  useEffect(() => {
    if (new URLSearchParams(window.location.search).get("tab") === "engine") {
      setTab("engine");
    }
  }, []);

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
  // A tab opened inside the click is allowed by the browser; one opened after waiting is not.
  const beginLaunch = (id: string) => {
    const tab = window.open("", "_blank");
    tab?.document.write(
      "<title>Starting…</title><body style='background:#020807;color:#06d6a0;" +
        "font-family:monospace;padding:2rem'>Starting " +
        (LAUNCH_NAMES[id] || id) +
        "…</body>",
    );
    popupRef.current = tab;
    setLaunching(id);
  };

  const openView = (view: "meanwhile" | "jarvis") =>
    view === "jarvis" ? setJarvis(true) : setMeanwhile(true);

  const openService = (id: string) => {
    const service = CANOPY_SERVICES[id];
    if (!service) return;
    if (service.tab) return setTab(service.tab);
    // Starting a service uses the host's Docker, and Jarvis shows its vitals: both need the login.
    if (service.secure && !authed && (service.launch || service.view)) {
      return setOpening(id);
    }
    if (service.view) return openView(service.view);
    if (service.launch) return beginLaunch(id);
    if (service.secure) setOpening(id);
    else router.push(service.url);
  };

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
                    <div className={styles.agentId}>{bot.code}</div>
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
                className={`${styles.feedTab} ${tab === "engine" ? styles.active : ""}`}
                onClick={() => setTab("engine")}
              >
                Engine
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
            {tab === "engine" && <EngineView scope="canopy" />}
          </div>
        </div>
      </div>
      {opening && CANOPY_SERVICES[opening] && (
        <SecureAccessModal
          isOpen
          onClose={() => setOpening(null)}
          targetUrl={CANOPY_SERVICES[opening].url}
          onAuthenticated={
            CANOPY_SERVICES[opening].launch || CANOPY_SERVICES[opening].view
              ? () => {
                  const service = CANOPY_SERVICES[opening];
                  setAuthed(true);
                  if (service.view) openView(service.view);
                  else beginLaunch(opening);
                }
              : undefined
          }
          title="ACCESS"
        />
      )}
      {launching && !meanwhile && CANOPY_SERVICES[launching] && (
        <ServiceLauncher
          key={launching}
          id={launching}
          name={LAUNCH_NAMES[launching] || launching}
          url={CANOPY_SERVICES[launching].url}
          popup={popupRef.current}
          onClose={() => setLaunching(null)}
        />
      )}
      {meanwhile && <MeanwhileView onClose={() => setMeanwhile(false)} />}
      {jarvis && authed && <JarvisView onClose={() => setJarvis(false)} />}
      {hover && hovered && (
        <AgentHoverCard
          image={hovered.image}
          name={hovered.name}
          subtitle={`${hovered.code} · ${hovered.role}`}
          tags={hovered.domains.slice(0, 4)}
          tagline={hovered.tagline}
          sections={[
            { title: "Personality", items: hovered.personality },
            { title: "Core Capabilities", items: hovered.capabilities },
          ]}
          x={hover.x}
          y={hover.y}
        />
      )}
    </>
  );
}
