const Database = require("better-sqlite3");
const path = require("path");
const dbPath = path.join(process.cwd(), "..", "data", "incubator_lean.db");
const db = new Database(dbPath, { readonly: true });

try {
  console.log(
    "Agents:",
    db
      .prepare(
        `SELECT DISTINCT agent_id, agent_name FROM episodes ORDER BY agent_id`,
      )
      .all().length,
  );
  console.log(
    "Messages:",
    db
      .prepare(
        `SELECT id, from_agent, from_name, to_agent, content, ts as timestamp FROM messages ORDER BY ts DESC LIMIT 10`,
      )
      .all().length,
  );
  console.log(
    "Journals:",
    db
      .prepare(
        `SELECT id, agent_id, day, summary FROM journal ORDER BY day DESC, id DESC LIMIT 10`,
      )
      .all().length,
  );
  console.log(
    "Tool Stats:",
    db
      .prepare(
        `SELECT tool_name, COUNT(*) as count FROM steps WHERE kind = 'tool' GROUP BY tool_name ORDER BY count DESC`,
      )
      .all().length,
  );
} catch (e) {
  console.error("SQLITE ERROR:", e);
}
