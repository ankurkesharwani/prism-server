# 7. The library: database, scanning and tags

**Code:** `core/library.py`

The `Library` class is TagDLNA's model: everything it knows about your videos. Nothing else touches the database. This page has no DLNA in it; it's the data side that the DLNA tree ([doc 5](05-content-directory.md)) and the web UI ([doc 9](09-web-ui.md)) are views of.

## The database

A single SQLite file (`--db`, default `./tagdlna.db`). The schema is the `SCHEMA` string at the top of `library.py`:

```mermaid
erDiagram
    videos ||--o{ video_tags : has
    tags ||--o{ video_tags : "used by"
    videos {
        int id PK
        text path "Travel/Japan/kyoto.mp4 (unique)"
        text title "kyoto"
        int size "bytes"
        real mtime "file modification time"
        real added "when first seen"
        int rating "0 = unrated, 1..5"
        int liked "1, 0 or -1"
    }
    tags {
        int id PK
        text name "unique, lower case"
    }
    video_tags {
        int video_id FK
        int tag_id FK
        text source "'auto' or 'manual'"
    }
    folder_rules {
        text folder "'' = whole library"
        text tag
    }
    saved_searches {
        int id PK
        text name "unique"
        text query
    }
    meta {
        text key PK "uuid, update_id, last_search, last_scan"
        text value
    }
```

Things worth knowing:

- **Paths are stored relative to the media folder, always with `/`**, even on Windows. `Library.full_path()` turns one back into a real path. You can move the whole media folder and keep your tags.
- **`video_tags.source`** separates tags the program computes (`auto`) from tags you added (`manual`). The two are handled very differently (below).
- **`ON DELETE CASCADE`**: deleting a video row deletes its tag links automatically. SQLite only enforces this with `PRAGMA foreign_keys=ON`, which `Library.db()` sets on every connection.
- **`meta`** is a small key/value table: the device UUID, the update counter, the latest web search.

### Migrations

`CREATE TABLE IF NOT EXISTS` doesn't change a table that already exists, so columns added later (`rating`, `liked`) wouldn't appear in old databases. On startup `Library.__init__` reads the current columns with `PRAGMA table_info(videos)` and runs the matching `ALTER TABLE` from `MIGRATIONS` for any that are missing. To add a column in future, add it to both `SCHEMA` and `MIGRATIONS`.

### Connections and locking

```python
with library.db() as conn:          # opens a connection
    conn.execute(...)               # rows can be read like dicts: row["path"]
                                    # commits on success, always closes
```

A new connection per operation keeps threads apart (SQLite connections shouldn't be shared between threads). Write methods also hold `self.lock`, so a scan and a tag edit can't interleave. WAL mode (`PRAGMA journal_mode=WAL`) lets readers continue while a write is in progress.

### Reading videos

`query_videos(conn, where, params, order, limit)` is the one query everything uses. It fetches each video *with all its tags* in a single SQL statement by packing the tags into one string with `GROUP_CONCAT`, separated by the ASCII control characters 30 and 31 (which can't occur in tag names), and `_row_to_video()` unpacks them. The result is the **video dict** used everywhere:

```python
{"id": 42, "path": "Travel/Japan/kyoto.mp4", "title": "kyoto", "size": 1073741824,
 "added": 1733800000.0, "tags": [("favourite", "manual"), ("japan", "auto")],
 "rating": 4, "liked": 1}
```

## Scanning

`Library.scan()` brings the database in line with the folder. It runs at startup, every `--rescan` minutes (default 10) on a background thread, and when you press **Rescan**.

```mermaid
flowchart TD
    A[_find_video_files: walk the media folder] --> B{for each file on disk}
    B -- path already in DB --> C[size or mtime changed?<br/>update the row]
    B -- new path --> D{a missing file with the<br/>same name and size?}
    D -- yes --> E[moved/renamed:<br/>update that row's path<br/>keeps id, tags, rating]
    D -- no --> F[INSERT new video]
    B --> G[rows whose file is gone<br/>and wasn't matched: DELETE]
    G --> H[_recompute_auto_tags]
    H --> I[bump update_id if anything changed]
```

**Finding files** (`_find_video_files`): `os.walk` the media folder following symlinks, keeping files whose extension is in `VIDEO_MIME`. Names starting with `.` are skipped, both files and folders; that is also what hides the trash folder.

### Move detection

If you rename `Travel/` to `Trips/`, every video's path changes. Without care, the scan would delete every video (and your manual tags and ratings) and add them back as new.

So before deleting, the scan checks: is there a *missing* file (in the database, not on disk) with **the same file name and size** as a *new* file? If so it's treated as the same video moved, and the existing row's path is updated. The video keeps its ID, manual tags, rating, and its URL in players. Name + size is a cheap heuristic that is right in practice; it doesn't need to read file contents.

## Tags

### Automatic tags

`auto_tags(path, folder_rules)` computes a video's automatic tags from three sources:

| Source | Example | Turn off with |
|---|---|---|
| Folder names | `Travel/Japan/kyoto.mp4` → `travel`, `japan` | `--no-folder-tags` |
| VR hints in the file name | `beach_8K_180_LR.mp4` → `8k`, `vr180`, `3d-sbs` | `--no-vr-tags` |
| Folder rules (made in the web UI) | rule "Travel → trip" → `trip` on everything under `Travel/` | delete the rule |

The VR hints come from `VR_TOKENS` in `constants.py`: the file name is split on anything that isn't a letter or digit, and each piece is looked up.

`_recompute_auto_tags()` **throws away every automatic tag and recomputes them all** from scratch. That sounds wasteful, but it's simple and can never get out of sync: after a scan, a new folder rule, or a removed rule, automatic tags are exactly what the rules say. It's fast enough for libraries of thousands of videos.

### Manual tags

`add_tags()` inserts links with `source='manual'`. If the video already had that tag automatically, the link is upgraded to manual (`ON CONFLICT … DO UPDATE SET source='manual'`), and `_recompute_auto_tags()` uses `INSERT OR IGNORE` so it never downgrades a manual link back to auto.

`remove_tags()` deletes links and then recomputes auto tags. So removing an *automatic* tag has no lasting effect; it comes straight back. That's why the web UI only offers ✕ on manual tags.

Tag names are normalised by `util.normalize_tag()`: lower case, single spaces, at most 64 characters. `Sunset  Views` and `sunset views` are the same tag.

Unused tags are deleted (`_delete_unused_tags`) so the tag list never shows empty tags.

## Ratings and likes

Two integer columns on `videos`: `rating` (0 = unrated, 1–5 stars) and `liked` (1 liked, −1 disliked, 0 neither). `Library.rate(ids, rating=None, liked=None)` sets either or both. They survive moves like manual tags do, because they live on the video row.

## Saved searches and the latest search

`save_search(name, query)` stores a query under a name (saving under an existing name replaces it). `set_last_search(query)` stores the latest search typed in the web UI in `meta`. The web API calls it for every new search. Both become folders in the player ([doc 5](05-content-directory.md#searches-and-s-saved-searches)).

## The trash

With `--allow-delete`, `trash_videos(ids)` moves files into `.tagdlna-trash/` inside the media folder, keeping their subfolders, and deletes their rows.

- Moving within the same disk is an instant rename (`os.rename`). Only if that fails with `EXDEV` (*cross-device link*: the video is on another disk through a symlink) does `_move_file()` fall back to copy-then-delete. If the delete fails, it removes the copy again, so a failed delete never leaves a duplicate in the trash.
- Name clashes get ` (2)`, ` (3)` … (`_trash_destination`).
- The scanner skips hidden folders, so trashed videos don't come back on the next scan.
- `empty_trash()` deletes the folder for good.

Restoring is manual: move the file back out. It's then scanned as a *new* video. Move detection doesn't help here, because the row was deleted when the video was trashed, so manual tags and ratings are lost.

## Next

[8. Search and filters →](08-search-and-filters.md)
