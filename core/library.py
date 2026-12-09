"""The video library: everything Prism knows about your videos.

This module owns the SQLite database and the media folder on disk. It:

* scans the media folder and keeps the ``videos`` table in sync with it
  (noticing new, changed, moved and removed files),
* computes *automatic* tags (folder names, VR hints in filenames, folder rules)
  and stores *manual* tags you add in the web UI,
* stores star ratings and likes/dislikes,
* stores saved searches and the "latest web search",
* moves deleted videos to a trash folder,
* answers queries ("all videos with these tags", "search for X", ...).

Both the DLNA side (``content_tree.py``) and the web UI side (``api.py``) read
and change the library only through this class.

A *video* is passed around as a plain dict (easy to turn into JSON)::

    {
        "id": 42,                          # database id, stable across renames
        "path": "Travel/Japan/kyoto.mp4",  # relative to the media folder, always "/"-separated
        "title": "kyoto",                  # file name without extension
        "size": 1073741824,                # bytes
        "added": 1733800000.0,             # unix time when first seen
        "tags": [("japan", "auto"), ("favourite", "manual")],   # sorted by name
        "rating": 4,                       # 0 = unrated, 1..5 stars
        "liked": 1,                        # 1 = liked, -1 = disliked, 0 = neither
    }
"""

import errno
import logging
import os
import re
import shutil
import sqlite3
import threading
import time
import uuid
from contextlib import contextmanager

from .constants import VIDEO_MIME, VR_TOKENS
from .search import matches, parse_query, sort_videos
from .util import normalize_tag

log = logging.getLogger("prism")

# --------------------------------------------------------------------------- database layout

SCHEMA = """
-- Small key/value store: the server's UPnP uuid, the update counter, the latest web search, ...
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT);

-- One row per video file found under the media folder.
CREATE TABLE IF NOT EXISTS videos(
    id INTEGER PRIMARY KEY, path TEXT UNIQUE NOT NULL, title TEXT NOT NULL,
    size INTEGER NOT NULL, mtime REAL NOT NULL, added REAL NOT NULL,
    rating INTEGER NOT NULL DEFAULT 0,  -- 0 = unrated, 1..5 stars
    liked INTEGER NOT NULL DEFAULT 0);  -- 1 = liked, -1 = disliked, 0 = neither

-- Every tag name in use.
CREATE TABLE IF NOT EXISTS tags(id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL);

-- Which video has which tag. 'auto' tags are recomputed from scratch by _recompute_auto_tags();
-- 'manual' tags are only ever changed by the user.
CREATE TABLE IF NOT EXISTS video_tags(
    video_id INTEGER NOT NULL REFERENCES videos(id) ON DELETE CASCADE,
    tag_id INTEGER NOT NULL REFERENCES tags(id) ON DELETE CASCADE,
    source TEXT NOT NULL,              -- 'manual' or 'auto'
    PRIMARY KEY(video_id, tag_id));
CREATE INDEX IF NOT EXISTS video_tags_tag ON video_tags(tag_id);

-- "Every video under <folder> gets <tag>" rules made in the web UI. folder '' = whole library.
CREATE TABLE IF NOT EXISTS folder_rules(folder TEXT NOT NULL, tag TEXT NOT NULL, PRIMARY KEY(folder, tag));

-- Searches saved in the web UI; each one becomes a folder in the player.
CREATE TABLE IF NOT EXISTS saved_searches(id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL, query TEXT NOT NULL);
"""

# Columns added after the first release. CREATE TABLE IF NOT EXISTS doesn't touch an
# existing table, so older databases get these columns added on startup instead.
MIGRATIONS = {
    "rating": "ALTER TABLE videos ADD COLUMN rating INTEGER NOT NULL DEFAULT 0",
    "liked": "ALTER TABLE videos ADD COLUMN liked INTEGER NOT NULL DEFAULT 0",
}

# Deleted videos are moved here (inside the media folder, so it's a cheap rename
# on the same disk). The scanner skips hidden folders, so they vanish from listings.
TRASH_DIR = ".prism-trash"
LEGACY_TRASH_DIR = ".tagdlna-trash"  # used before the project was renamed from TagDLNA to Prism

# Fetches videos together with all their tags in one query. The tags come back
# packed into one string: "name<RS>source<US>name<RS>source..." using the ASCII
# record/unit separator characters (30 and 31), which can't appear in tag names.
# _row_to_video() unpacks them.
VIDEO_SQL = """SELECT v.id, v.path, v.title, v.size, v.added, v.rating, v.liked,
  (SELECT GROUP_CONCAT(t.name || char(30) || vt.source, char(31))
     FROM video_tags vt JOIN tags t ON t.id = vt.tag_id WHERE vt.video_id = v.id) AS tags
  FROM videos v"""
TAG_SEPARATOR = "\x1f"         # char(31), between tags
TAG_SOURCE_SEPARATOR = "\x1e"  # char(30), between a tag's name and its source


class Library:
    """The video library. Safe to use from many threads at once.

    Reads open their own short-lived SQLite connection. Writes also hold
    ``self.lock`` so that a scan and, say, a tag edit can't interleave.
    """

    def __init__(self, media_root, db_path, folder_tags=True, vr_tags=True):
        """
        media_root:  the folder of videos (scanned recursively)
        db_path:     SQLite file to keep tags etc. in (created if missing)
        folder_tags: auto-tag videos with the names of the folders they're in
        vr_tags:     auto-tag VR formats found in file names (180, 360, SBS, 8K, ...)
        """
        self.root = os.path.abspath(media_root)
        self.db_path = os.path.abspath(db_path)
        self.folder_tags = folder_tags
        self.vr_tags = vr_tags
        self.lock = threading.RLock()
        with self.db() as conn:
            # WAL lets readers keep reading while a write is in progress.
            conn.execute("PRAGMA journal_mode=WAL")
            conn.executescript(SCHEMA)
            existing_columns = {row[1] for row in conn.execute("PRAGMA table_info(videos)")}
            for column, alter_sql in MIGRATIONS.items():
                if column not in existing_columns:
                    conn.execute(alter_sql)

    @contextmanager
    def db(self):
        """A database connection that commits on success and always closes.

            with library.db() as conn:
                conn.execute(...)
        """
        conn = sqlite3.connect(self.db_path, timeout=30)
        conn.row_factory = sqlite3.Row  # rows can be read like dicts: row["path"]
        conn.execute("PRAGMA foreign_keys=ON")  # makes ON DELETE CASCADE work
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    # ------------------------------------------------------------------ meta values

    @staticmethod
    def get_meta(conn, key, default=None):
        row = conn.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return row[0] if row else default

    @staticmethod
    def _set_meta(conn, key, value):
        conn.execute("INSERT INTO meta(key,value) VALUES(?,?) "
                     "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, str(value)))

    @staticmethod
    def _bump_update_id(conn):
        """Increase the library's change counter.

        DLNA players can ask for this number (the ContentDirectory's "SystemUpdateID")
        and compare it to the last value they saw to know whether cached folder
        listings are stale. Call this after any change players should notice.
        """
        conn.execute("INSERT INTO meta(key,value) VALUES('update_id','1') "
                     "ON CONFLICT(key) DO UPDATE SET value=CAST(value AS INTEGER)+1")

    def device_uuid(self):
        """This server's permanent UPnP identity, created on first run.

        Players remember servers by this id, so it must stay the same across restarts.
        """
        with self.lock, self.db() as conn:
            device_id = self.get_meta(conn, "uuid")
            if not device_id:
                device_id = str(uuid.uuid4())
                self._set_meta(conn, "uuid", device_id)
            return device_id

    def update_id(self):
        """The current change counter (see _bump_update_id)."""
        with self.db() as conn:
            return int(self.get_meta(conn, "update_id", 1))

    def full_path(self, relative_path):
        """Absolute path on disk of a video's "/"-separated library path."""
        return os.path.join(self.root, *relative_path.split("/"))

    # ------------------------------------------------------------------ scanning

    def auto_tags(self, relative_path, folder_rules):
        """The automatic tags a video at `relative_path` should have.

        folder_rules: [(folder, tag)] pairs from the folder_rules table.
        """
        tags = set()
        parts = relative_path.split("/")
        folders, file_name = parts[:-1], parts[-1]

        # "Travel/Japan/kyoto.mp4" -> travel, japan
        if self.folder_tags:
            for folder in folders:
                tag = normalize_tag(folder)
                if tag:
                    tags.add(tag)

        # "beach_8K_180_LR.mp4" -> 8k, vr180, 3d-sbs
        if self.vr_tags:
            stem = os.path.splitext(file_name)[0].lower()
            for token in re.split(r"[^a-z0-9]+", stem):
                if token in VR_TOKENS:
                    tags.add(VR_TOKENS[token])

        # Folder rules apply to the folder and everything below it.
        for rule_folder, rule_tag in folder_rules:
            if rule_folder == "" or relative_path.startswith(rule_folder + "/"):
                tags.add(rule_tag)
        return tags

    def _find_video_files(self):
        """{relative path: (size, mtime)} for every video file under the media folder.

        Hidden files and folders (starting with ".") are skipped, which is also
        what hides the trash folder.
        """
        found = {}
        for dir_path, subdir_names, file_names in os.walk(self.root, followlinks=True):
            # Editing subdir_names in place tells os.walk which folders to descend into.
            subdir_names[:] = sorted(d for d in subdir_names if not d.startswith("."))
            for file_name in file_names:
                extension = os.path.splitext(file_name)[1].lower()
                if file_name.startswith(".") or extension not in VIDEO_MIME:
                    continue
                full_path = os.path.join(dir_path, file_name)
                try:
                    stat = os.stat(full_path)
                except OSError:
                    continue  # vanished or unreadable; ignore it this time
                relative_path = os.path.relpath(full_path, self.root).replace(os.sep, "/")
                found[relative_path] = (stat.st_size, stat.st_mtime)
        return found

    def scan(self):
        """Bring the database in line with the media folder. Returns a summary dict.

        Runs at startup, every --rescan minutes and when you press Rescan.
        """
        with self.lock:
            started = time.time()
            on_disk = self._find_video_files()
            with self.db() as conn:
                in_db = {row["path"]: (row["id"], row["size"], row["mtime"])
                         for row in conn.execute("SELECT id, path, size, mtime FROM videos")}
                missing = {path: info for path, info in in_db.items() if path not in on_disk}

                # A file that disappeared from one place and appeared in another with
                # the same file name and size was probably moved or its folder renamed.
                # Reusing its row keeps its id, manual tags and rating.
                missing_by_name_and_size = {}
                for path, (video_id, size, _) in missing.items():
                    file_name = path.rsplit("/", 1)[-1]
                    missing_by_name_and_size.setdefault((file_name, size), []).append(path)

                added = moved = changed = 0
                now = time.time()
                for path, (size, mtime) in sorted(on_disk.items()):
                    file_name = path.rsplit("/", 1)[-1]
                    title = os.path.splitext(file_name)[0]

                    if path in in_db:  # known file: just note size/date changes
                        video_id, old_size, old_mtime = in_db[path]
                        if old_size != size or old_mtime != mtime:
                            conn.execute("UPDATE videos SET size=?, mtime=? WHERE id=?", (size, mtime, video_id))
                            changed += 1
                        continue

                    move_candidates = missing_by_name_and_size.get((file_name, size))
                    if move_candidates:  # moved/renamed: update the old row
                        old_path = move_candidates.pop()
                        video_id = missing.pop(old_path)[0]
                        conn.execute("UPDATE videos SET path=?, title=?, mtime=? WHERE id=?",
                                     (path, title, mtime, video_id))
                        moved += 1
                    else:  # brand new
                        conn.execute("INSERT INTO videos(path, title, size, mtime, added) VALUES(?,?,?,?,?)",
                                     (path, title, size, mtime, now))
                        added += 1

                # Whatever is still missing is really gone. ON DELETE CASCADE removes its tags.
                for video_id, _, _ in missing.values():
                    conn.execute("DELETE FROM videos WHERE id=?", (video_id,))

                self._recompute_auto_tags(conn)
                if added or moved or changed or missing:
                    self._bump_update_id(conn)
                self._set_meta(conn, "last_scan", now)

            summary = {"videos": len(on_disk), "added": added, "moved": moved, "changed": changed,
                       "removed": len(missing), "seconds": round(time.time() - started, 2)}
            log.info("Scan: %(videos)d videos (%(added)d new, %(moved)d moved, %(removed)d removed) "
                     "in %(seconds)ss", summary)
            return summary

    def _recompute_auto_tags(self, conn):
        """Throw away all automatic tags and compute them again from scratch.

        Simple and always correct: called after scans and after anything that can
        change automatic tags (folder rules, removing tags). Manual tags are untouched.
        """
        folder_rules = [(row[0], row[1]) for row in conn.execute("SELECT folder, tag FROM folder_rules")]
        conn.execute("DELETE FROM video_tags WHERE source='auto'")
        tag_id_by_name = {row[1]: row[0] for row in conn.execute("SELECT id, name FROM tags")}
        new_links = []
        for video_id, path in conn.execute("SELECT id, path FROM videos").fetchall():
            for tag in self.auto_tags(path, folder_rules):
                if tag not in tag_id_by_name:
                    tag_id_by_name[tag] = conn.execute("INSERT INTO tags(name) VALUES(?)", (tag,)).lastrowid
                new_links.append((video_id, tag_id_by_name[tag]))
        # OR IGNORE: if the video already has this tag manually, the manual link wins.
        conn.executemany("INSERT OR IGNORE INTO video_tags(video_id, tag_id, source) VALUES(?,?,'auto')", new_links)
        self._delete_unused_tags(conn)

    @staticmethod
    def _delete_unused_tags(conn):
        conn.execute("DELETE FROM tags WHERE id NOT IN (SELECT DISTINCT tag_id FROM video_tags)")

    # ------------------------------------------------------------------ editing

    def add_tags(self, video_ids, tag_names):
        """Add manual tags to videos. A tag the video already had automatically becomes manual."""
        tag_names = [name for name in (normalize_tag(raw) for raw in tag_names) if name]
        with self.lock, self.db() as conn:
            existing_ids = {row[0] for row in conn.execute("SELECT id FROM videos")}
            video_ids = [video_id for video_id in video_ids if video_id in existing_ids]
            for name in tag_names:
                conn.execute("INSERT OR IGNORE INTO tags(name) VALUES(?)", (name,))
                tag_id = conn.execute("SELECT id FROM tags WHERE name=?", (name,)).fetchone()[0]
                conn.executemany("INSERT INTO video_tags(video_id, tag_id, source) VALUES(?,?,'manual') "
                                 "ON CONFLICT(video_id, tag_id) DO UPDATE SET source='manual'",
                                 [(video_id, tag_id) for video_id in video_ids])
            self._bump_update_id(conn)

    def remove_tags(self, video_ids, tag_names):
        """Remove tags from videos.

        Automatic tags come straight back when they're recomputed, so in effect
        only manual tags can be removed (turn off the source to drop auto ones).
        """
        tag_names = [name for name in (normalize_tag(raw) for raw in tag_names) if name]
        with self.lock, self.db() as conn:
            for name in tag_names:
                row = conn.execute("SELECT id FROM tags WHERE name=?", (name,)).fetchone()
                if row:
                    conn.executemany("DELETE FROM video_tags WHERE video_id=? AND tag_id=?",
                                     [(video_id, row[0]) for video_id in video_ids])
            self._recompute_auto_tags(conn)
            self._bump_update_id(conn)

    def set_folder_rule(self, folder, tag, add=True):
        """Add (or remove) a rule "every video under `folder` gets `tag`"."""
        with self.lock, self.db() as conn:
            if add:
                conn.execute("INSERT OR IGNORE INTO folder_rules(folder, tag) VALUES(?,?)", (folder, tag))
            else:
                conn.execute("DELETE FROM folder_rules WHERE folder=? AND tag=?", (folder, tag))
            self._recompute_auto_tags(conn)
            self._bump_update_id(conn)

    def save_search(self, name, query):
        """Save a search (replacing one with the same name). It becomes a folder in players."""
        with self.lock, self.db() as conn:
            conn.execute("INSERT INTO saved_searches(name, query) VALUES(?,?) "
                         "ON CONFLICT(name) DO UPDATE SET query=excluded.query", (name, query))
            self._bump_update_id(conn)

    def delete_search(self, search_id):
        with self.lock, self.db() as conn:
            conn.execute("DELETE FROM saved_searches WHERE id=?", (search_id,))
            self._bump_update_id(conn)

    def set_last_search(self, query):
        """Remember the latest search typed in the web UI (shown in players as a folder).

        This is how you "search from the headset": players can't type, so you
        search on the web page and open "Latest web search" in the player.
        """
        with self.lock, self.db() as conn:
            if self.get_meta(conn, "last_search") != query:
                self._set_meta(conn, "last_search", query)
                self._bump_update_id(conn)

    def rate(self, video_ids, rating=None, liked=None):
        """Set the star rating (0-5) and/or like state (-1, 0, 1) of videos. None = leave as is."""
        with self.lock, self.db() as conn:
            if rating is not None:
                conn.executemany("UPDATE videos SET rating=? WHERE id=?",
                                 [(rating, video_id) for video_id in video_ids])
            if liked is not None:
                conn.executemany("UPDATE videos SET liked=? WHERE id=?",
                                 [(liked, video_id) for video_id in video_ids])
            self._bump_update_id(conn)

    # ------------------------------------------------------------------ trash

    @property
    def trash_dir(self):
        """The trash folder. A trash made before the rename keeps being used until it's emptied."""
        trash = os.path.join(self.root, TRASH_DIR)
        legacy_trash = os.path.join(self.root, LEGACY_TRASH_DIR)
        if not os.path.isdir(trash) and os.path.isdir(legacy_trash):
            return legacy_trash
        return trash

    def _trash_destination(self, relative_path):
        """Where a video goes in the trash; adds " (2)", " (3)", ... if that name is taken."""
        destination = os.path.join(self.trash_dir, *relative_path.split("/"))
        stem, extension = os.path.splitext(destination)
        copy_number = 2
        while os.path.lexists(destination):
            destination = f"{stem} ({copy_number}){extension}"
            copy_number += 1
        return destination

    @staticmethod
    def _move_file(source, destination):
        """Rename source to destination; copy + delete only across disks (e.g. a symlinked subfolder).

        Unlike shutil.move, a failure never leaves a copy behind in the trash.
        """
        try:
            os.rename(source, destination)
            return
        except OSError as error:
            if error.errno != errno.EXDEV:  # EXDEV = "cross-device link": different disks
                raise
        shutil.copy2(source, destination)
        try:
            os.unlink(source)
        except OSError:
            os.unlink(destination)  # couldn't remove the original: undo the copy
            raise

    def trash_videos(self, video_ids):
        """Move videos to the trash folder and forget them (and their tags and ratings).

        Returns (paths moved to the trash, paths that couldn't be moved).
        """
        trashed, failed = [], []
        with self.lock, self.db() as conn:
            for video_id in video_ids:
                row = conn.execute("SELECT path FROM videos WHERE id=?", (video_id,)).fetchone()
                if not row:
                    continue
                relative_path = row[0]
                source = self.full_path(relative_path)
                try:
                    if os.path.lexists(source):  # already gone from disk: just forget it
                        destination = self._trash_destination(relative_path)
                        os.makedirs(os.path.dirname(destination), exist_ok=True)
                        self._move_file(source, destination)
                except OSError as error:
                    log.warning("Could not move %s to the trash: %s", relative_path, error)
                    failed.append(relative_path)
                    continue
                conn.execute("DELETE FROM videos WHERE id=?", (video_id,))
                trashed.append(relative_path)
                log.info("Moved to trash: %s", relative_path)
            if trashed:
                self._delete_unused_tags(conn)
                self._bump_update_id(conn)
        return trashed, failed

    def trash_info(self):
        """{"videos": number of files in the trash, "bytes": their total size}."""
        file_count = total_bytes = 0
        for dir_path, _, file_names in os.walk(self.trash_dir):
            for file_name in file_names:
                try:
                    total_bytes += os.path.getsize(os.path.join(dir_path, file_name))
                    file_count += 1
                except OSError:
                    pass
        return {"videos": file_count, "bytes": total_bytes}

    def empty_trash(self):
        """Permanently delete everything in the trash folder. Returns what was deleted."""
        with self.lock:
            deleted = self.trash_info()
            if os.path.isdir(self.trash_dir):
                shutil.rmtree(self.trash_dir)
            log.info("Emptied trash: %(videos)d files, %(bytes)d bytes", deleted)
            return deleted

    # ------------------------------------------------------------------ queries
    # Methods taking `conn` run inside a connection the caller already opened,
    # so several queries can share one connection (and one consistent snapshot).

    @staticmethod
    def _row_to_video(row):
        tags = []
        if row["tags"]:
            for packed in row["tags"].split(TAG_SEPARATOR):
                name, _, source = packed.partition(TAG_SOURCE_SEPARATOR)
                tags.append((name, source))
        tags.sort()
        return {"id": row["id"], "path": row["path"], "title": row["title"],
                "size": row["size"], "added": row["added"], "tags": tags,
                "rating": row["rating"], "liked": row["liked"]}

    def query_videos(self, conn, where="", params=(), order="v.title COLLATE NOCASE", limit=None):
        """Videos matching an SQL condition on the videos table (aliased `v`), as dicts.

            library.query_videos(conn, "v.rating >= ?", (4,), order="v.rating DESC")
        """
        sql = VIDEO_SQL + (f" WHERE {where}" if where else "") + f" ORDER BY {order}"
        if limit:
            sql += f" LIMIT {int(limit)}"
        return [self._row_to_video(row) for row in conn.execute(sql, params)]

    def search_with(self, conn, query):
        """Videos matching a search query (see search.py for the syntax), in the query's sort order."""
        terms = parse_query(query)
        return sort_videos([video for video in self.query_videos(conn) if matches(video, terms)], terms)

    def search(self, query):
        with self.db() as conn:
            return self.search_with(conn, query)

    def upnp_search(self, criteria):
        """Handle a DLNA "Search" request from a player.

        Players send criteria like ``dc:title contains "kyoto" and upnp:class derivedfrom
        "object.item.videoItem"``. Rather than implement that whole language we take
        every quoted value (except class names like "object.item...") and search for
        it as a phrase, which gives sensible results for what players actually send.
        """
        quoted_values = [value for value in re.findall(r'"((?:[^"\\]|\\.)*)"', criteria or "")
                         if value and not value.startswith("object.")]
        return self.search(" ".join('"%s"' % value.replace('"', "") for value in quoted_values))

    def get_video(self, video_id):
        with self.db() as conn:
            found = self.query_videos(conn, "v.id=?", (video_id,))
            return found[0] if found else None

    @staticmethod
    def tag_counts(conn):
        """[(tag id, tag name, number of videos)] for every tag, by name."""
        return conn.execute("SELECT t.id, t.name, COUNT(*) FROM tags t JOIN video_tags vt ON vt.tag_id=t.id "
                            "GROUP BY t.id ORDER BY t.name").fetchall()

    def all_folders(self):
        """Every folder (and parent folder) that contains videos, e.g. ["Travel", "Travel/Japan"]."""
        with self.db() as conn:
            folders = set()
            for (path,) in conn.execute("SELECT path FROM videos"):
                parent_parts = path.split("/")[:-1]
                for depth in range(1, len(parent_parts) + 1):
                    folders.add("/".join(parent_parts[:depth]))
            return sorted(folders, key=str.lower)

    def overview(self):
        """Tags, folder rules, saved searches, folders and the video count, for the web UI's sidebar."""
        with self.db() as conn:
            tags = [{"name": name, "count": count} for _, name, count in self.tag_counts(conn)]
            rules = [{"folder": row[0], "tag": row[1]} for row in
                     conn.execute("SELECT folder, tag FROM folder_rules ORDER BY folder, tag")]
            searches = [{"id": row[0], "name": row[1], "query": row[2]} for row in
                        conn.execute("SELECT id, name, query FROM saved_searches ORDER BY name COLLATE NOCASE")]
            video_count = conn.execute("SELECT COUNT(*) FROM videos").fetchone()[0]
        return {"tags": tags, "rules": rules, "searches": searches,
                "folders": self.all_folders(), "videos": video_count}
