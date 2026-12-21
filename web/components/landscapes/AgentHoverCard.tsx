"use client";

import { useLayoutEffect, useRef, useState } from "react";
import styles from "./landscape.module.css";

/** The card that follows the cursor over a resident in the left bar. */
export default function AgentHoverCard({
  image,
  name,
  subtitle,
  tags,
  tagline,
  sections,
  x,
  y,
}: {
  image: string;
  name: string;
  subtitle: string;
  tags: string[];
  /** One line on what the resident is for. */
  tagline?: string;
  /** Longer details (personality, capabilities) as titled bullet lists. */
  sections?: { title: string; items: string[] }[];
  x: number;
  y: number;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const [height, setHeight] = useState(200);
  // Measure the card so a tall one is lifted to stay fully on screen.
  useLayoutEffect(() => {
    if (ref.current) setHeight(ref.current.offsetHeight);
  }, [tagline, sections, tags]);
  const left = Math.min(x, window.innerWidth - 300);
  const top = Math.max(8, Math.min(y, window.innerHeight - height - 16));
  return (
    <div ref={ref} className={styles.agentHoverCard} style={{ left, top }}>
      <div className={styles.hoverHeader}>
        <img
          src={image}
          alt={name}
          className={styles.hoverAvatar}
          onError={(e) => (e.currentTarget.style.visibility = "hidden")}
        />
        <div>
          <h4 className={styles.hoverName}>{name}</h4>
          <span className={styles.hoverArchetype}>{subtitle}</span>
        </div>
      </div>
      {tagline && <p className={styles.hoverTagline}>{tagline}</p>}
      {sections?.map((section) => (
        <div key={section.title} className={styles.hoverSection}>
          <div className={styles.hoverSectionTitle}>{section.title}</div>
          <ul className={styles.hoverList}>
            {section.items.map((item) => (
              <li key={item}>{item}</li>
            ))}
          </ul>
        </div>
      ))}
      <div className={styles.hoverInterests}>
        {tags.map((tag) => (
          <span key={tag} className={styles.hoverInterestTag}>
            {tag}
          </span>
        ))}
      </div>
    </div>
  );
}
