import hashlib
import io
import json
import os
import re
import sqlite3
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

from PIL import Image

from asciigen.config import ROOT


def key(*parts):
    return hashlib.sha256(
        json.dumps(parts, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()


def valid_cache_name(k, name):
    # Values restored from SQLite must identify a single generated cache file.
    return (
        isinstance(k, str)
        and re.fullmatch(r"[A-Za-z0-9_-]+", k)
        and name in (k + ".txt", k + ".png", k + ".grid")
    )


class Store:
    def __init__(self, root=None, limit=512):
        self.root = Path(root or os.getenv("ASCIIGEN_HOME", ROOT / ".runtime"))
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.limit = limit * 2**20
        with self.db() as c:
            c.executescript("""
            CREATE TABLE IF NOT EXISTS cache (key TEXT PRIMARY KEY, file TEXT, size INTEGER, at REAL);
            CREATE TABLE IF NOT EXISTS history (id INTEGER PRIMARY KEY, prompt TEXT, seed INTEGER, image TEXT, art TEXT, at REAL);
            CREATE TABLE IF NOT EXISTS history_sequence (singleton INTEGER PRIMARY KEY CHECK(singleton = 1), last_id INTEGER NOT NULL);
            INSERT OR IGNORE INTO history_sequence VALUES (1, 0);
            CREATE TABLE IF NOT EXISTS context (history_id INTEGER PRIMARY KEY, metadata TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY,value TEXT);
            CREATE TABLE IF NOT EXISTS exports (file TEXT, at REAL);
            """)

    @contextmanager
    def db(self):
        c = sqlite3.connect(self.root / "studio.sqlite3", timeout=15)
        try:
            with c:
                yield c
        finally:
            c.close()

    def put(self, k, obj):
        stream = io.BytesIO()
        if isinstance(obj, Image.Image):
            obj.save(stream, "PNG")
            data = stream.getvalue()
            ext = ".png"
        elif isinstance(obj, bytes):
            data, ext = obj, ".grid"
        else:
            data = obj.encode()
            ext = ".txt"
        if not valid_cache_name(k, k + ext):
            raise ValueError("Invalid cache key")
        with self.db() as c:
            c.execute("BEGIN IMMEDIATE")
            target = self.root / (k + ext)
            with tempfile.NamedTemporaryFile(dir=self.root, delete=False) as f:
                f.write(data)
            os.replace(f.name, target)
            c.execute(
                "INSERT OR REPLACE INTO cache VALUES(?,?,?,?)",
                (k, target.name, len(data), time.time()),
            )
            size = c.execute("SELECT SUM(size) FROM cache").fetchone()[0]
            for old, name, n in c.execute("SELECT key,file,size FROM cache ORDER BY at").fetchall():
                if size <= self.limit:
                    break
                if valid_cache_name(old, name):
                    (self.root / name).unlink(missing_ok=True)
                c.execute("DELETE FROM cache WHERE key=?", (old,))
                size -= n

    def get(self, k):
        with self.db() as c:
            c.execute("BEGIN IMMEDIATE")
            row = c.execute("SELECT file,size FROM cache WHERE key=?", (k,)).fetchone()
            if row:
                name, size = row
                try:
                    if not valid_cache_name(k, name):
                        raise ValueError("Invalid cache entry")
                    path = self.root / name
                    if path.is_symlink() or not path.is_file() or path.stat().st_size != size:
                        raise ValueError("Invalid cache file")
                    if path.suffix == ".png":
                        with Image.open(path) as im:
                            value = im.convert("RGB")
                    elif path.suffix == ".grid":
                        if size > 56_000_000:
                            raise ValueError("Invalid master size")
                        value = path.read_bytes()
                    else:
                        value = path.read_bytes().decode()
                except (OSError, ValueError, Image.DecompressionBombError):
                    c.execute("DELETE FROM cache WHERE key=?", (k,))
                    return None
                c.execute("UPDATE cache SET at=? WHERE key=?", (time.time(), k))
                return value

    def record(self, prompt, seed, img, art, metadata=None):
        with self.db() as c:
            # Reserve a never-reused ID, including when upgrading an existing history.
            c.execute("""
                UPDATE history_sequence
                SET last_id = MAX(last_id, COALESCE((SELECT MAX(id) FROM history), 0)) + 1
            """)
            cursor = c.execute(
                """INSERT INTO history(id,prompt,seed,image,art,at)
                   SELECT last_id,?,?,?,?,? FROM history_sequence""",
                (prompt, seed, img, art, time.time()),
            )

            idx = cursor.lastrowid
            if metadata:
                c.execute("INSERT INTO context VALUES(?,?)", (idx, json.dumps(metadata)))
            return idx

    def recall(self, idx):
        with self.db() as c:
            row = c.execute(
                "SELECT id,prompt,seed,image,art,metadata FROM history LEFT JOIN context ON history_id=id WHERE id=?",
                (idx,),
            ).fetchone()
        if row is None:
            raise ValueError("Unknown history ID")
        return row[:5], json.loads(row[5] or "{}")

    def history(self, limit=100):
        with self.db() as c:
            return c.execute(
                "SELECT id,prompt,seed,image,art FROM history ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()

    def delete_history(self, ids):
        """Remove only history and its attached conversation metadata."""
        entries = [(idx,) for idx in ids]
        with self.db() as c:
            # Preserve IDs that predate the sequence, even if the newest row is deleted.
            c.execute("""
                UPDATE history_sequence
                SET last_id = MAX(last_id, COALESCE((SELECT MAX(id) FROM history), 0))
            """)
            c.executemany("DELETE FROM context WHERE history_id = ?", entries)
            return c.executemany("DELETE FROM history WHERE id = ?", entries).rowcount

    def pref(self, name, value=None):
        with self.db() as c:
            if value is None:
                row = c.execute("SELECT value FROM settings WHERE key=?", (name,)).fetchone()
                return json.loads(row[0]) if row else {}
            c.execute("INSERT OR REPLACE INTO settings VALUES(?,?)", (name, json.dumps(value)))

    def export_master(self, result, fmt, pixels, check):
        from asciigen.engine.grid_export import FORMATS, export

        if fmt not in FORMATS:
            raise ValueError("Use /save txt, ansi, png, html or svg")
        directory = ROOT / "outputs"
        directory.mkdir(parents=True, exist_ok=True)
        name = time.strftime("%Y%m%d-%H%M%S") + "-" + uuid4().hex[:8] + "." + fmt
        path = export(directory / name, result.master, result.settings, pixels, check)
        with self.db() as c:
            c.execute("INSERT INTO exports VALUES(?,?)", (name, time.time()))
        return path

    def export(self, art):
        directory = ROOT / "outputs"
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / (
            time.strftime("%Y%m%d-%H%M%S")
            + "-"
            + uuid4().hex[:8]
            + (".ans" if "\033" in art else ".txt")
        )
        with path.open("x", encoding="utf-8", newline="\n") as output:
            output.write(art + "\n")
        with self.db() as c:
            c.execute("INSERT INTO exports VALUES(?,?)", (path.name, time.time()))
        return path
