import Link from "next/link";
import styles from "./LandscapeHeader.module.css";

interface LandscapeHeaderProps {
  /** Lower-case page name; the "//" prefix is added here. */
  title: string;
  tagline?: string;
  /** Where the back link goes, and the name it shows. */
  backHref: string;
  backLabel: string;
  /** "hero" opens a page with a large centred title; "bar" is the compact strip above a dashboard. */
  variant?: "hero" | "bar";
}

/** Back link, "//" title and optional tagline shared by the landscape pages. */
export default function LandscapeHeader({
  title,
  tagline,
  backHref,
  backLabel,
  variant = "hero",
}: LandscapeHeaderProps) {
  return (
    <header className={`${styles.header} ${styles[variant]}`}>
      <Link href={backHref} className={`${styles.backLink} cursor-hover`}>
        <svg width="20" height="20" viewBox="0 0 20 20" fill="none">
          <path d="M12 4L6 10L12 16" stroke="currentColor" strokeWidth="2" />
        </svg>
        {backLabel}
      </Link>
      <h1 className={styles.title}>
        <span className={styles.titlePrefix}>{"//"}</span>
        <span className={styles.titleText}>{title}</span>
      </h1>
      {tagline && <p className={styles.tagline}>{tagline}</p>}
    </header>
  );
}
