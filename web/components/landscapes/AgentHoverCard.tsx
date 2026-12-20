"use client";

import styles from "./landscape.module.css";

/** The card that follows the cursor over a resident in the left bar. */
export default function AgentHoverCard({
  image,
  name,
  subtitle,
  tags,
  x,
  y,
}: {
  image: string;
  name: string;
  subtitle: string;
  tags: string[];
  x: number;
  y: number;
}) {
  const left = Math.min(x, window.innerWidth - 300);
  const top = Math.min(y, window.innerHeight - 200);
  return (
    <div className={styles.agentHoverCard} style={{ left, top }}>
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
