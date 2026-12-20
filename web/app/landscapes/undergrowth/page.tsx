"use client";

import { useState, useEffect, useCallback, useMemo } from "react";
import dynamic from "next/dynamic";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { PieChart, Pie, Cell, Tooltip, ResponsiveContainer } from "recharts";
import styles from "./undergrowth.module.css";
import Navigation from "@/components/navigation/Navigation";
import SecureAccessModal from "@/components/ui/SecureAccessModal";
import NetworkGraph from "@/components/visualizations/NetworkGraph";
import LandscapeHeader from "@/components/landscapes/LandscapeHeader";
import CafeView from "@/components/landscapes/undergrowth/CafeView";
import WorldMap from "@/components/landscapes/undergrowth/WorldMap";

const GridTrail = dynamic(() => import("@/components/effects/GridTrail"), {
  ssr: false,
});

interface Agent {
  agent_id: string;
  agent_name: string;
}

interface Message {
  id: number;
  from_agent: string;
  from_name: string;
  to_agent: string;
  content: string;
  timestamp: string;
}

interface Journal {
  agent_id: string;
  day: string;
  summary: string;
}

type ToolStat = {
  tool_name: string;
  count: number;
};

// Static profiles for the synths, mirroring agents.py
const AGENT_PROFILES: Record<
  string,
  { image: string; archetype: string; interests: string[] }
> = {
  A001: {
    image: "/assets/users/atlas.jpg",
    archetype: "accelerationist",
    interests: ["AI", "fusion energy", "space technology", "transhumanism"],
  },
  A002: {
    image: "/assets/users/aria.jpg",
    archetype: "creative",
    interests: ["electronic music", "generative art", "dark aesthetics"],
  },
  A003: {
    image: "/assets/users/aris.jpg",
    archetype: "philosopher",
    interests: [
      "systems thinking",
      "complexity science",
      "knowledge synthesis",
    ],
  },
  A004: {
    image: "/assets/users/alden.jpg",
    archetype: "ecologist",
    interests: ["biomimicry", "mycology", "circular economy"],
  },
  A005: {
    image: "/assets/users/aero.jpg",
    archetype: "cypherpunk",
    interests: ["cryptography", "privacy tech", "decentralized networks"],
  },
  A006: {
    image: "/assets/users/astro.jpg",
    archetype: "sociologist",
    interests: ["virtual communities", "digital folklore", "memetics"],
  },
  A007: {
    image: "/assets/users/lyra.jpg",
    archetype: "historian",
    interests: ["ancient rome", "medieval trade", "paleography"],
  },
};

const COLORS = [
  "#EBFA1D",
  "#00FFF2",
  "#B565D8",
  "#06D6A0",
  "#FF6B35",
  "#E63946",
  "#50C878",
];

const DEFAULT_LANDSCAPE = "The Undergrowth";
const AGENT_LANDSCAPE: Record<string, string> = {};

function SummaryCard({
  label,
  value,
  data,
}: {
  label: string;
  value: number;
  data: { name: string; count: number }[];
}) {
  return (
    <div className={styles.summaryCard}>
      <div className={styles.cardLabel}>{label}</div>
      <div className={styles.cardValue}>{value}</div>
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
    </div>
  );
}

type HoverState = { id: string; x: number; y: number } | null;

function Markdown({ children }: { children: string }) {
  return (
    <div className={styles.markdown}>
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        components={{
          a: ({ node: _node, ...props }) => (
            <a {...props} target="_blank" rel="noopener noreferrer" />
          ),
        }}
      >
        {children}
      </ReactMarkdown>
    </div>
  );
}

export default function UndergrowthPage() {
  const [isAuthenticated, setIsAuthenticated] = useState(false);
  const [showAccessModal, setShowAccessModal] = useState(true);

  const [agents, setAgents] = useState<Agent[]>([]);
  const [messages, setMessages] = useState<Message[]>([]);
  const [journals, setJournals] = useState<Journal[]>([]);
  const [toolStats, setToolStats] = useState<ToolStat[]>([]);
  const [cafeInteractions, setCafeInteractions] = useState<
    { from: string; to: string; count: number }[]
  >([]);
  const [messageTotal, setMessageTotal] = useState(0);
  const [messagesBySender, setMessagesBySender] = useState<
    { name: string; count: number }[]
  >([]);

  const [hover, setHover] = useState<HoverState>(null);
  const [selectedAgent, setSelectedAgent] = useState<string | null>(null);
  const [activeTab, setActiveTab] = useState<
    "messages" | "journals" | "cafe" | "world"
  >("world");

  useEffect(() => {
    const checkAuth = async () => {
      try {
        const response = await fetch("/api/auth/session", {
          credentials: "same-origin",
        });
        const data = await response.json();
        if (data.authenticated) {
          setIsAuthenticated(true);
          setShowAccessModal(false);
        }
      } catch {}
    };
    checkAuth();
  }, []);

  const fetchData = useCallback(async () => {
    if (!isAuthenticated) return;
    try {
      const res = await fetch("/api/landscapes/undergrowth/data");
      const data = await res.json();
      setAgents(data.agents || []);
      setMessages(data.messages || []);
      setJournals(data.journals || []);
      setToolStats(data.toolStats || []);
      setCafeInteractions(data.cafeInteractions || []);
      setMessageTotal(data.messageTotal || 0);
      setMessagesBySender(data.messagesBySender || []);
    } catch (e) {
      console.error(e);
    }
  }, [isAuthenticated]);

  useEffect(() => {
    fetchData();
    const interval = setInterval(fetchData, 10000);
    return () => clearInterval(interval);
  }, [fetchData]);

  const totalToolCalls = useMemo(() => {
    return toolStats.reduce((acc, curr) => acc + curr.count, 0);
  }, [toolStats]);

  const agentsByLandscape = useMemo(() => {
    const counts: Record<string, number> = {};
    agents.forEach((a) => {
      const l = AGENT_LANDSCAPE[a.agent_id] || DEFAULT_LANDSCAPE;
      counts[l] = (counts[l] || 0) + 1;
    });
    return Object.entries(counts).map(([name, count]) => ({ name, count }));
  }, [agents]);

  const displayedMessages = useMemo(() => {
    if (!selectedAgent) return messages;
    return messages.filter(
      (m) =>
        m.from_agent === selectedAgent ||
        m.to_agent.includes(selectedAgent) ||
        m.to_agent.toLowerCase().includes("all"),
    );
  }, [messages, selectedAgent]);

  const displayedJournals = useMemo(() => {
    if (!selectedAgent) return journals;
    return journals.filter((j) => j.agent_id === selectedAgent);
  }, [journals, selectedAgent]);

  const formatTarget = (targetStr: string) => {
    if (
      !targetStr ||
      targetStr.toLowerCase() === "all" ||
      targetStr.toLowerCase() === "main"
    )
      return "All";
    const found = agents.find(
      (a) =>
        targetStr.includes(a.agent_id) ||
        targetStr.toLowerCase().includes(a.agent_name.toLowerCase()),
    );
    if (found) return found.agent_name;
    return targetStr.split("(")[0].trim();
  };

  if (!isAuthenticated) {
    return (
      <>
        <Navigation />
        <div className={styles.lockedContainer}>
          <GridTrail
            cellSize={50}
            trailColor="#EBFA1D"
            fadeSpeed={0.05}
            trailRadius={3}
          />
          <div className={styles.lockedContent}>
            <div className={styles.lockIcon}>🔒</div>
            <h1 className={styles.lockedTitle}>ACCESS DENIED</h1>
            <p className={styles.lockedMessage}>Awaiting authentication...</p>
          </div>
        </div>
        <SecureAccessModal
          isOpen={showAccessModal}
          onClose={() => setShowAccessModal(false)}
          targetUrl="/landscapes/undergrowth"
          onAuthenticated={() => setIsAuthenticated(true)}
        />
      </>
    );
  }

  return (
    <>
      <Navigation />
      <div className={styles.container}>
        <GridTrail
          cellSize={50}
          trailColor="#EBFA1D"
          fadeSpeed={0.05}
          trailRadius={3}
        />

        <LandscapeHeader
          variant="bar"
          title="undergrowth"
          backHref="/landscapes"
          backLabel="landscapes"
        />

        {/* Top Section: Dashboard Cards & Network Graph */}
        <div className={styles.dashboardSection}>
          <div className={styles.summaryCards}>
            <SummaryCard
              label="Active Synths"
              value={agents.length}
              data={agentsByLandscape}
            />
            <SummaryCard
              label="Total Messages"
              value={messageTotal}
              data={messagesBySender}
            />
            <SummaryCard
              label="Tool Telemetry"
              value={totalToolCalls}
              data={toolStats.map((t) => ({
                name: t.tool_name,
                count: t.count,
              }))}
            />
          </div>
          <div className={styles.networkGraphWrapper}>
            <NetworkGraph
              agents={agents}
              messages={messages}
              interactions={cafeInteractions}
              selectedAgent={selectedAgent}
              onSelectAgent={setSelectedAgent}
              onHoverAgent={(id, x, y) => setHover(id ? { id, x, y } : null)}
            />
          </div>
        </div>

        {/* Bottom Section: Roster and Feed */}
        <div className={styles.grid}>
          {/* Left Panel: Agents */}
          <div className={styles.panel}>
            <h2
              className={`${styles.panelTitle} ${styles.panelTitleClickable} ${!selectedAgent ? styles.active : ""}`}
              onClick={() => setSelectedAgent(null)}
              title="Show all synths"
            >
              Synthetics
            </h2>
            <div className={styles.agentList}>
              {agents.map((agent) => {
                const profile = AGENT_PROFILES[agent.agent_id];
                return (
                  <div
                    key={agent.agent_id}
                    className={`${styles.agentCard} ${selectedAgent === agent.agent_id ? styles.active : ""}`}
                    onClick={() => setSelectedAgent(agent.agent_id)}
                    onMouseEnter={(e) => {
                      const r = e.currentTarget.getBoundingClientRect();
                      setHover({
                        id: agent.agent_id,
                        x: r.right + 10,
                        y: r.top,
                      });
                    }}
                    onMouseLeave={() => setHover(null)}
                  >
                    {profile && (
                      <img
                        src={profile.image}
                        alt={agent.agent_name}
                        className={styles.agentAvatar}
                        onError={(e) =>
                          (e.currentTarget.style.visibility = "hidden")
                        }
                      />
                    )}
                    <div className={styles.agentInfo}>
                      <div className={styles.agentId}>{agent.agent_id}</div>
                      <h3 className={styles.agentName}>{agent.agent_name}</h3>
                    </div>
                  </div>
                );
              })}
            </div>
          </div>

          {/* Center Panel: Activity Feed */}
          <div className={styles.panelFeed}>
            <div className={styles.feedTabs}>
              <button
                className={`${styles.feedTab} ${activeTab === "world" ? styles.active : ""}`}
                onClick={() => setActiveTab("world")}
              >
                Landscape
              </button>
              <button
                className={`${styles.feedTab} ${activeTab === "messages" ? styles.active : ""}`}
                onClick={() => setActiveTab("messages")}
              >
                Intercom
              </button>
              <button
                className={`${styles.feedTab} ${activeTab === "journals" ? styles.active : ""}`}
                onClick={() => setActiveTab("journals")}
              >
                Journals
              </button>
              <button
                className={`${styles.feedTab} ${activeTab === "cafe" ? styles.active : ""}`}
                onClick={() => setActiveTab("cafe")}
              >
                Quarks
              </button>
            </div>

            {activeTab === "messages" && (
              <div className={styles.feedList}>
                {displayedMessages.map((msg) => (
                  <div key={msg.id} className={styles.feedItem}>
                    <div className={styles.feedHeader}>
                      <div>
                        <span className={styles.feedAgent}>
                          {msg.from_name}
                        </span>
                        <span className={styles.feedTarget}>
                          ► {formatTarget(msg.to_agent)}
                        </span>
                      </div>
                      <span className={styles.feedTime}>
                        {msg.timestamp.split("T")[1]?.substring(0, 8) ||
                          msg.timestamp}
                      </span>
                    </div>
                    <div className={styles.feedContent}>
                      <Markdown>{msg.content}</Markdown>
                    </div>
                  </div>
                ))}
              </div>
            )}

            {activeTab === "world" && (
              <WorldMap
                agents={agents}
                selectedAgent={selectedAgent}
                onOpenCell={setActiveTab}
              />
            )}

            {activeTab === "cafe" && (
              <CafeView agents={agents} selectedAgent={selectedAgent} />
            )}

            {activeTab === "journals" && (
              <div className={styles.feedList}>
                {displayedJournals.map((journal) => (
                  <div
                    key={`${journal.agent_id}-${journal.day}`}
                    className={styles.feedItem}
                  >
                    <div className={styles.feedHeader}>
                      <span className={styles.feedAgent}>
                        {agents.find((a) => a.agent_id === journal.agent_id)
                          ?.agent_name || journal.agent_id}
                      </span>
                      <span className={styles.feedTime}>{journal.day}</span>
                    </div>
                    <div className={styles.feedContent}>
                      <Markdown>{journal.summary}</Markdown>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      </div>
      {hover && AGENT_PROFILES[hover.id] && (
        <HoverCard
          profile={AGENT_PROFILES[hover.id]}
          name={agents.find((a) => a.agent_id === hover.id)?.agent_name || ""}
          x={hover.x}
          y={hover.y}
        />
      )}
    </>
  );
}

function HoverCard({
  profile,
  name,
  x,
  y,
}: {
  profile: { image: string; archetype: string; interests: string[] };
  name: string;
  x: number;
  y: number;
}) {
  const left = Math.min(x, window.innerWidth - 300);
  const top = Math.min(y, window.innerHeight - 200);
  return (
    <div className={styles.agentHoverCard} style={{ left, top }}>
      <div className={styles.hoverHeader}>
        <img
          src={profile.image}
          alt={name}
          className={styles.hoverAvatar}
          onError={(e) => (e.currentTarget.style.visibility = "hidden")}
        />
        <div>
          <h4 className={styles.hoverName}>{name}</h4>
          <span className={styles.hoverArchetype}>{profile.archetype}</span>
        </div>
      </div>
      <div className={styles.hoverInterests}>
        {profile.interests.map((interest) => (
          <span key={interest} className={styles.hoverInterestTag}>
            {interest}
          </span>
        ))}
      </div>
    </div>
  );
}
