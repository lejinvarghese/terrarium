"use client";

import { useState, useEffect, useCallback, useMemo } from "react";
import dynamic from "next/dynamic";
import Image from "next/image";
import { PieChart, Pie, Cell, Tooltip, ResponsiveContainer } from "recharts";
import styles from "./incubator.module.css";
import Navigation from "@/components/navigation/Navigation";
import SecureAccessModal from "@/components/ui/SecureAccessModal";
import NetworkGraph from "@/components/visualizations/NetworkGraph";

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

interface ToolStat {
  tool_name: string;
  count: number;
}

// Static mapping for the new incubator generation based on agents.py
const AGENT_PROFILES: Record<
  string,
  { image: string; archetype: string; interests: string[] }
> = {
  A001: {
    image: "/assets/users/nyx.jpg",
    archetype: "accelerationist",
    interests: ["AI", "fusion energy", "space technology", "transhumanism"],
  },
  A002: {
    image: "/assets/users/anya.jpg",
    archetype: "creative",
    interests: ["electronic music", "generative art", "dark aesthetics"],
  },
  A003: {
    image: "/assets/users/sage.jpg",
    archetype: "philosopher",
    interests: [
      "systems thinking",
      "complexity science",
      "knowledge synthesis",
    ],
  },
  A004: {
    image: "/assets/users/freya.jpg",
    archetype: "ecologist",
    interests: ["biomimicry", "mycology", "circular economy"],
  },
  A005: {
    image: "/assets/users/pepper.jpg",
    archetype: "cypherpunk",
    interests: ["cryptography", "privacy tech", "decentralized networks"],
  },
  A006: {
    image: "/assets/users/casper.jpg",
    archetype: "sociologist",
    interests: ["virtual communities", "digital folklore", "memetics"],
  },
  A007: {
    image: "/assets/users/cassia.jpg",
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

export default function IncubatorPage() {
  const [isAuthenticated, setIsAuthenticated] = useState(false);
  const [showAccessModal, setShowAccessModal] = useState(true);

  const [agents, setAgents] = useState<Agent[]>([]);
  const [messages, setMessages] = useState<Message[]>([]);
  const [journals, setJournals] = useState<Journal[]>([]);
  const [toolStats, setToolStats] = useState<ToolStat[]>([]);

  const [selectedAgent, setSelectedAgent] = useState<string | null>(null);
  const [activeTab, setActiveTab] = useState<"messages" | "journals">(
    "messages",
  );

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
      const res = await fetch("/api/incubator/data");
      const data = await res.json();
      setAgents(data.agents || []);
      setMessages(data.messages || []);
      setJournals(data.journals || []);
      setToolStats(data.toolStats || []);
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
          onSuccess={() => setIsAuthenticated(true)}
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

        <header className={styles.header}>
          <h1 className={styles.title}>
            <span className={styles.titlePrefix}>{"//"}</span>
            <b>incubator</b>
          </h1>
        </header>

        {/* Top Section: Dashboard Cards & Network Graph */}
        <div className={styles.dashboardSection}>
          <div className={styles.summaryCards}>
            <div className={styles.summaryCard}>
              <div className={styles.cardLabel}>Active Agents</div>
              <div className={styles.cardValue}>{agents.length}</div>
            </div>
            <div className={styles.summaryCard}>
              <div className={styles.cardLabel}>Total Messages</div>
              <div className={styles.cardValue}>{messages.length}</div>
            </div>
            <div className={styles.summaryCard}>
              <div className={styles.cardLabel}>Tool Telemetry</div>
              <div className={styles.cardValue}>{totalToolCalls}</div>
              <div className={styles.chartContainer}>
                <ResponsiveContainer width="100%" height="100%">
                  <PieChart>
                    <Pie
                      data={toolStats}
                      cx="50%"
                      cy="100%"
                      startAngle={180}
                      endAngle={0}
                      innerRadius={40}
                      outerRadius={60}
                      paddingAngle={5}
                      dataKey="count"
                    >
                      {toolStats.map((entry, index) => (
                        <Cell
                          key={`cell-${index}`}
                          fill={COLORS[index % COLORS.length]}
                        />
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
          </div>
          <div className={styles.networkGraphWrapper}>
            <NetworkGraph
              agents={agents}
              messages={messages}
              selectedAgent={selectedAgent}
              onSelectAgent={setSelectedAgent}
            />
          </div>
        </div>

        {/* Bottom Section: Roster and Feed */}
        <div className={styles.grid}>
          {/* Left Panel: Agents */}
          <div className={styles.panel}>
            <h2 className={styles.panelTitle}>Roster</h2>
            <div className={styles.agentList}>
              <div
                className={`${styles.agentCard} ${!selectedAgent ? styles.active : ""}`}
                onClick={() => setSelectedAgent(null)}
              >
                <div className={styles.agentInfo}>
                  <h3 className={styles.agentName}>[ ALL AGENTS ]</h3>
                </div>
              </div>
              {agents.map((agent) => {
                const profile = AGENT_PROFILES[agent.agent_id];
                return (
                  <div
                    key={agent.agent_id}
                    className={`${styles.agentCard} ${selectedAgent === agent.agent_id ? styles.active : ""}`}
                    onClick={() => setSelectedAgent(agent.agent_id)}
                  >
                    {profile && (
                      <img
                        src={profile.image}
                        alt={agent.agent_name}
                        className={styles.agentAvatar}
                      />
                    )}
                    <div className={styles.agentInfo}>
                      <div className={styles.agentId}>{agent.agent_id}</div>
                      <h3 className={styles.agentName}>{agent.agent_name}</h3>
                    </div>

                    {/* Hover Card */}
                    {profile && (
                      <div className={styles.agentHoverCard}>
                        <div className={styles.hoverHeader}>
                          <img
                            src={profile.image}
                            alt={agent.agent_name}
                            className={styles.hoverAvatar}
                          />
                          <div>
                            <h4 className={styles.hoverName}>
                              {agent.agent_name}
                            </h4>
                            <span className={styles.hoverArchetype}>
                              {profile.archetype}
                            </span>
                          </div>
                        </div>
                        <div className={styles.hoverInterests}>
                          {profile.interests.map((interest) => (
                            <span
                              key={interest}
                              className={styles.hoverInterestTag}
                            >
                              {interest}
                            </span>
                          ))}
                        </div>
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          </div>

          {/* Center Panel: Activity Feed */}
          <div className={styles.panelFeed}>
            <div className={styles.feedTabs}>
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
                    <div className={styles.feedContent}>{msg.content}</div>
                  </div>
                ))}
              </div>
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
                    <div className={styles.feedContent}>{journal.summary}</div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      </div>
    </>
  );
}
