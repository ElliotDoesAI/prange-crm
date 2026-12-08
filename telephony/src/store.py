"""Local message store for a dedicated single-workspace phone service."""

import os
import sqlite3
from contextlib import contextmanager
from uuid import uuid4


@contextmanager
def database():
    db = sqlite3.connect(os.getenv("PHONE_DATABASE", "phone.sqlite3"), timeout=10)
    db.row_factory = sqlite3.Row
    try:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS threads (
                id TEXT PRIMARY KEY, local TEXT NOT NULL, contact TEXT NOT NULL,
                stopped INTEGER NOT NULL DEFAULT 0, unread INTEGER NOT NULL DEFAULT 0,
                archived INTEGER NOT NULL DEFAULT 0, UNIQUE(local, contact)
            );
            CREATE TABLE IF NOT EXISTS messages (
                id TEXT PRIMARY KEY, thread TEXT NOT NULL, direction TEXT NOT NULL,
                kind TEXT NOT NULL, body TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
            );
            CREATE INDEX IF NOT EXISTS message_thread ON messages(thread, created_at);
            CREATE TABLE IF NOT EXISTS call_consent (
                thread TEXT NOT NULL, granted INTEGER NOT NULL, actor TEXT NOT NULL,
                method TEXT NOT NULL, recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE INDEX IF NOT EXISTS consent_thread ON call_consent(thread);
            CREATE TABLE IF NOT EXISTS keyword_replies (
                event_id TEXT PRIMARY KEY, body TEXT NOT NULL, sent INTEGER NOT NULL DEFAULT 0,
                claimed_until INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS voice_calls (
                id TEXT PRIMARY KEY, thread TEXT NOT NULL, stage TEXT NOT NULL
            );
        """)
        with db:
            yield db
    finally:
        db.close()


def get_thread(db, local, contact):
    db.execute("INSERT OR IGNORE INTO threads(id, local, contact) VALUES (?, ?, ?)",
               (uuid4().hex, local, contact))
    return db.execute("SELECT * FROM threads WHERE local=? AND contact=?", (local, contact)).fetchone()


def add_message(db, message_id, thread_id, direction, kind, body):
    inserted = db.execute(
        "INSERT OR IGNORE INTO messages(id, thread, direction, kind, body) VALUES (?, ?, ?, ?, ?)",
        (message_id, thread_id, direction, kind, body),
    ).rowcount
    if inserted and direction == "inbound":
        db.execute("UPDATE threads SET unread=unread+1, archived=0 WHERE id=?", (thread_id,))
    return inserted
