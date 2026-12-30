"""Creates the tables, and adds the columns a database made before them lacks. Runs on startup (``main.py``).

The bot itself keeps nothing: Reddit is its memory of what's been posted. This
database only records each sweep, the engagement of the posts it read, and the
subreddit's numbers day by day, for the dashboard.
"""
import sqlite3

from db.session import connect


def init_db():
    conn = connect()
    try:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                -- UTC, ISO 8601 with the offset, so the browser shows them in its own time
                started_at TEXT NOT NULL,
                finished_at TEXT,
                -- A RunStatus value (schemas/enums.py)
                status TEXT NOT NULL,
                -- The sites searched, in the order searched, comma-separated
                sites_searched TEXT NOT NULL DEFAULT '',
                -- What was posted; NULL unless the status is posted
                site TEXT,
                title TEXT,
                article_url TEXT,
                reddit_url TEXT,
                -- Why it didn't finish: one line, then the traceback(s), a failed site's under its name
                error TEXT,
                error_details TEXT,
                -- The sites it couldn't search to the end, as JSON: [{"site", "status", "error"}]. NULL on
                -- runs from before it was kept, and until the run finishes
                site_errors TEXT
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS posts (
                -- The bot's posts (those with a site's flair), as the latest sweep to read each found them
                reddit_id TEXT PRIMARY KEY,
                site TEXT NOT NULL,
                title TEXT NOT NULL,
                reddit_url TEXT NOT NULL,
                -- UTC, ISO 8601 with the offset, like the runs' times
                posted_at TEXT NOT NULL,
                -- Upvotes less downvotes, the bot's own upvote included
                score INTEGER NOT NULL,
                comments INTEGER NOT NULL,
                checked_at TEXT NOT NULL
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS subreddit_days (
                -- The subreddit day by day (UTC, 2026-12-27), as the latest sweep to read each day found it.
                -- NULL is a number Reddit didn't give (bot/helpers/activity.py says what each is)
                day TEXT PRIMARY KEY,
                visits INTEGER,
                unique_visitors INTEGER,
                joined INTEGER,
                members INTEGER,
                posts INTEGER,
                posts_removed INTEGER,
                comments INTEGER,
                comments_removed INTEGER,
                checked_at TEXT NOT NULL
            )
        """)
        # The runs find their post's engagement by its address
        conn.execute("CREATE INDEX IF NOT EXISTS posts_reddit_url ON posts (reddit_url)")
        run_migrations(conn)
        conn.commit()
    finally:
        conn.close()


def run_migrations(conn: sqlite3.Connection) -> None:
    """Adds the columns a database made by an earlier release lacks. init_db commits."""
    columns = {row["name"] for row in conn.execute("PRAGMA table_info(runs)")}
    if "site_errors" not in columns:
        # NULL on the runs already there: they didn't record how each site went
        conn.execute("ALTER TABLE runs ADD COLUMN site_errors TEXT")
