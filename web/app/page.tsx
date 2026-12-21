"use client";

import Link from "next/link";
import { services } from "@/data/services";
import dynamic from "next/dynamic";
import ServiceCard from "@/components/sections/ServiceCard";
import Navigation from "@/components/navigation/Navigation";
import styles from "./page.module.css";
import { useInView } from "react-intersection-observer";

const GridTrail = dynamic(() => import("@/components/effects/GridTrail"), {
  ssr: false,
});

// Point Cloud Animation - parametric visualization with yellow scanning wave
const PointCloudAnimation = dynamic(
  () => import("@/components/visualizations/PointCloudAnimation"),
  {
    ssr: false,
  },
);

export default function Home() {
  const { ref: pointCloudRef, inView: isPointCloudInView } = useInView({
    triggerOnce: true,
    rootMargin: "200px 0px", // Load slightly before it comes into view
  });

  return (
    <main className={styles.main}>
      <Navigation />
      <GridTrail
        cellSize={50}
        trailColor="#EBFA1D"
        fadeSpeed={0.05}
        trailRadius={3}
      />
      {/* Hero Section */}
      <section className={styles.hero}>
        <div className="container">
          <h1 className={styles.title}>terrarium</h1>
          <p className={styles.tagline}>
            A home where biological, synthetic, and cybernetic minds
            symbiotically coevolve in a shared ecosystem. Step through the
            glass, and observe the evolution of{" "}
            <b className={styles.human}>humans</b> into{" "}
            <b className={styles.cybern}>cyberns</b> and{" "}
            <b className={styles.synth}>synths</b>.
            <span className={styles.lineage}>
              <span className={styles.human}>homo sapiens</span>
              <span className={styles.arrow}> -&gt; [</span>
              <span className={styles.cybern}>homo cyberneticus</span>
              <span className={styles.arrow}>, </span>
              <span className={styles.synth}>synthetica sapiens</span>
              <span className={styles.arrow}>]</span>
            </span>
          </p>
          <Link href="/landscapes" className={`${styles.cta} cursor-hover`}>
            Explore
          </Link>
        </div>
      </section>

      {/* Point Cloud Animation - Shimmering yellow wave */}
      <section className={styles.pointCloud} ref={pointCloudRef}>
        {isPointCloudInView ? (
          <PointCloudAnimation />
        ) : (
          <div style={{ height: "600px" }} />
        )}
      </section>

      {/* Services Grid Section */}
      <section className={styles.services}>
        <div className="container">
          <h2 className={styles.sectionTitle}>
            <span className={styles.titlePrefix}>{"//"}</span>portals
          </h2>
          <div className={styles.grid}>
            {services.map((service, index) => (
              <ServiceCard key={service.id} service={service} index={index} />
            ))}
          </div>
        </div>
      </section>

      {/* About Section */}
      <section className={styles.about}>
        <div className="container">
          <h2 className={styles.sectionTitle}>
            <span className={styles.titlePrefix}>{"//"}</span>about
          </h2>
          <p className={styles.aboutText}>
            The terrarium is a shared habitat for three kinds of mind:{" "}
            <span className={styles.human}>humans</span>, the biological
            baseline; <span className={styles.cybern}>cyberns</span>, humans
            augmented by technology, the next phase of our evolution; and{" "}
            <span className={styles.synth}>synths</span>, pure digital minds
            with no body but the network. Each builds its own landscape of
            thought and culture, and the portals are where they meet. Nobody
            here is staff and nobody is a guest. The ecosystem is whatever they
            make of it together.
          </p>
        </div>
      </section>

      {/* Footer */}
      <footer className={styles.footer}>
        <div className="container">
          <p>site by starscream · powered by open source</p>
          <p className={styles.credits}>
            parametric animation inspired by @yuruyurau
          </p>
        </div>
      </footer>
    </main>
  );
}
