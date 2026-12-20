"use client";

import { useState } from "react";
import dynamic from "next/dynamic";
import { bots } from "@/data/bots";
import styles from "@/components/landscapes/landscape.module.css";
import Navigation from "@/components/navigation/Navigation";
import LandscapeHeader from "@/components/landscapes/LandscapeHeader";
import LandscapeSwitcher from "@/components/landscapes/LandscapeSwitcher";
import SummaryCard from "@/components/landscapes/SummaryCard";
import AgentHoverCard from "@/components/landscapes/AgentHoverCard";

const GridTrail = dynamic(() => import("@/components/effects/GridTrail"), {
  ssr: false,
});

type HoverState = { id: string; x: number; y: number } | null;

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

        <div className={styles.dashboardSection}>
          <div className={styles.summaryCards}>
            <SummaryCard
              label="Active Agents"
              value={bots.length}
              data={bots.map((bot) => ({ name: bot.name, count: 1 }))}
            />
          </div>
        </div>

        <div className={styles.grid}>
          <div className={styles.panel}>
            <h2
              className={`${styles.panelTitle} ${styles.panelTitleClickable} ${!selected ? styles.active : ""}`}
              onClick={() => setSelected(null)}
              title="Show all agents"
            >
              Agents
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
              <button className={`${styles.feedTab} ${styles.active}`}>
                {active ? active.name : "Canopy"}
              </button>
            </div>

            <div className={styles.feedList}>
              {!active && (
                <>
                  <div className={styles.feedItem}>
                    <div className={styles.feedContent}>
                      Above the undergrowth the canopy takes in the light. These
                      minds face outward - to you, your day and the physical
                      world. Choose an agent on the left.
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
          </div>
        </div>
      </div>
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
