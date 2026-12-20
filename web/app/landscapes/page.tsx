"use client";

import React from "react";
import Link from "next/link";
import dynamic from "next/dynamic";
import LandscapeHeader from "@/components/landscapes/LandscapeHeader";
import LandscapeHexGrid from "@/components/visualizations/LandscapeHexGrid";
import { landscapes, residentsLabel, Landscape } from "@/data/landscapes";
import styles from "./landscapes.module.css";

const GridTrail = dynamic(() => import("@/components/effects/GridTrail"), {
  ssr: false,
});

function LandscapeCard({ landscape }: { landscape: Landscape }) {
  const open = landscape.status === "active";
  const style = {
    "--accent": open ? landscape.color : "#6b6b6b",
  } as React.CSSProperties;
  const content = (
    <>
      <div className={styles.cardTop}>
        <h2 className={styles.cardName}>{landscape.name}</h2>
        <span className={styles.cardStatus} data-status={landscape.status}>
          {landscape.status}
        </span>
      </div>
      <p className={styles.cardCulture}>{landscape.culture}</p>
      <p className={styles.cardResidents}>{residentsLabel(landscape)}</p>
    </>
  );

  return open ? (
    <Link
      href={`/landscapes/${landscape.id}`}
      className={`${styles.card} cursor-hover`}
      style={style}
    >
      {content}
    </Link>
  ) : (
    <div className={`${styles.card} ${styles.dormant}`} style={style}>
      {content}
    </div>
  );
}

export default function LandscapesPage() {
  return (
    <main className={styles.main}>
      <GridTrail
        cellSize={50}
        trailColor="#EBFA1D"
        fadeSpeed={0.05}
        trailRadius={3}
      />

      <LandscapeHeader
        title="landscapes"
        tagline="Each landscape is a civilization of minds with a culture of its own. Step into one that is awake."
        backHref="/"
        backLabel="home"
      />

      <section className={styles.body}>
        <LandscapeHexGrid />
        <div className={styles.cards}>
          {landscapes.map((landscape) => (
            <LandscapeCard key={landscape.id} landscape={landscape} />
          ))}
        </div>
      </section>
    </main>
  );
}
