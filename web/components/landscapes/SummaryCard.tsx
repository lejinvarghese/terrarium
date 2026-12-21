"use client";

import { PieChart, Pie, Cell, Tooltip, ResponsiveContainer } from "recharts";
import styles from "./landscape.module.css";

const COLORS = [
  "#EBFA1D",
  "#00FFF2",
  "#B565D8",
  "#06D6A0",
  "#FF6B35",
  "#E63946",
  "#50C878",
];

/** A headline number with a donut breaking it down. */
export default function SummaryCard({
  label,
  value,
  data,
  caption,
}: {
  label: string;
  value: number;
  /** Omit for a plain number with no breakdown. */
  data?: { name: string; count: number }[];
  caption?: string;
}) {
  return (
    <div className={styles.summaryCard}>
      <div className={styles.cardLabel}>{label}</div>
      <div className={styles.cardValue}>{value}</div>
      {caption && <div className={styles.cardCaption}>{caption}</div>}
      {data && data.length > 0 && (
        <div className={styles.chartContainer}>
          <ResponsiveContainer width="100%" height="100%">
            <PieChart>
              <Pie
                data={data}
                dataKey="count"
                nameKey="name"
                cx="50%"
                cy="50%"
                innerRadius="55%"
                outerRadius="85%"
                paddingAngle={data.length > 1 ? 3 : 0}
                stroke="none"
              >
                {data.map((_, index) => (
                  <Cell key={index} fill={COLORS[index % COLORS.length]} />
                ))}
              </Pie>
              <Tooltip
                contentStyle={{
                  background: "rgba(10,10,10,0.9)",
                  border: "1px solid #EBFA1D",
                  borderRadius: "4px",
                }}
                itemStyle={{ color: "#EBFA1D" }}
              />
            </PieChart>
          </ResponsiveContainer>
        </div>
      )}
    </div>
  );
}
