import aiosqlite
import os

DB_PATH = "/app/orchestrator/db/autobench.db"
os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)

CREATE_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    rule_id TEXT NOT NULL,
    status TEXT NOT NULL,
    duration REAL,
    timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
);
"""

INSERT_RUN_SQL = "INSERT INTO runs (rule_id, status, duration) VALUES (?, ?, ?)"

async def init_db():
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(CREATE_TABLE_SQL)
        await db.commit()

async def log_run(rule_id, status, duration):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(INSERT_RUN_SQL, (rule_id, status, duration))
        await db.commit()
