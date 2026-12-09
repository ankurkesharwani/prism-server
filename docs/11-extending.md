# 11. Extending TagDLNA

Recipes for the most likely changes, each pointing at exactly which files to touch. They assume you've read [doc 2](02-architecture.md) and [doc 5](05-content-directory.md).

After any Python change, restart the server. After any frontend change, run `npm run build` (or use `npm run dev` while working; see [doc 9](09-web-ui.md#developing-the-ui)).

## Add a top-level folder to the player

Example: an **"Unrated"** folder listing videos with no stars.

1. **`core/constants.py`**: add it to `ROOT_CONTAINERS` where you want it to appear:

   ```python
   ("liked", "Liked"), ("rated", "By Rating"), ("unrated", "Unrated"),
   ```

2. **`core/content_tree.py`**, in `_root_children()`: give it a child count:

   ```python
   "unrated": conn.execute("SELECT COUNT(*) FROM videos WHERE rating=0").fetchone()[0],
   ```

3. **`core/content_tree.py`**, in `children()`: say what's inside:

   ```python
   if object_id == "unrated":
       return [Item(video, object_id) for video in library.query_videos(conn, "v.rating = 0")]
   ```

`describe()` already handles it, because every ID in `ROOT_TITLES` gets its title and parent `"0"` automatically. Check it with `./browse.sh unrated` ([doc 10](10-hands-on.md#3-browsing)).

**A container with sub-containers** (like "By Rating" → "4+ stars") needs an ID scheme for the children (e.g. `r:4`), a branch in `children()` for the parent listing `Container(...)`s, a branch for the child ID listing `Item(...)`s, and a branch in `describe()` returning the child's title and parent. Raise `NoSuchObject` for IDs that don't parse; players then get error 701.

## Add a search term

Example: **`added:7`** for "added in the last 7 days".

1. **`core/search.py`**: add the kind to `TERM_RE`:

   ```python
   TERM_RE = re.compile(r'(-?)(?:(tag|rating|is|folder|sort|added):)?(?:"([^"]*)"|(\S+))', re.I)
   ```

2. Handle it in `matches()`:

   ```python
   elif kind == "added":
       hit = value.isdigit() and video["added"] >= time.time() - int(value) * 86400
   ```

   (and `import time` at the top). Negation (`-added:7`) works automatically.

3. Optionally, offer it in the filter panel: add a field to `EMPTY_FILTERS` and a line to `filterTerms()` in `frontend/src/filters.js`, a `<Select>` in `FilterPanel.jsx`, and a chip in `ActiveFilters`.

It immediately works in saved searches and in the player's *Latest web search* folder too, because they all use `Library.search_with()`.

## Add a field to every video

Example: a **play count**.

1. **`core/library.py`**:
   - add `plays INTEGER NOT NULL DEFAULT 0` to the `videos` table in `SCHEMA` (for new databases),
   - add `"plays": "ALTER TABLE videos ADD COLUMN plays INTEGER NOT NULL DEFAULT 0"` to `MIGRATIONS` (for existing ones),
   - add `v.plays` to `VIDEO_SQL` and `"plays": row["plays"]` to `_row_to_video()`,
   - add a method that changes it, e.g. `increment_plays(video_id)`. Take `self.lock`, and call `_bump_update_id()` if players should notice.
2. **`core/api.py`**: add `"plays": video["plays"]` to `video_json()` so the browser gets it.
3. Wherever it should change: for plays, `Handler.serve_media()` when a request starts at byte 0 is a reasonable signal.

## Add a JSON API endpoint

1. **`core/api.py`**: add a branch to `WebApi.post()` (or a method plus a route in `Handler.route()` for a GET). Validate input and `raise ApiError("message")` for bad input; the user sees the message as a toast.
2. **`frontend/src/api.js`**: add a function to the `api` object.
3. **`frontend/src/App.jsx`**: write the action (wrap it in `guard(...)` so errors are shown) and pass it down to the component that needs it.

## Add a command-line option

1. **`server.py`**, `parse_args()`: `parser.add_argument(...)`.
2. Pass the value into whichever object needs it when `main()` builds it. Objects don't read `args` themselves; this keeps them easy to test.
3. Document it in the options table in the top-level `README.md`.

## Testing changes

There's no test suite yet. The approach used while building TagDLNA:

- **Record and compare.** Before refactoring, run a fixed set of `curl` requests (Browse every container type, every API endpoint, Range requests) against a copy of a small sample library and save the output. Afterwards, run them again and `diff`. Start the server with `PYTHONHASHSEED=0` so tag IDs come out the same on every run (automatic tags are computed from a Python `set`, whose order otherwise varies between runs).
- **Pure functions are easy to test directly**: `search.parse_query` / `matches`, `upnp.render_didl`, `Library.auto_tags`:

  ```python
  from core.search import parse_query, matches
  video = {"path": "Travel/kyoto.mp4", "tags": [("japan", "auto")], "rating": 4, "liked": 0, "added": 0, "size": 1}
  assert matches(video, parse_query("tag:japan rating:>=4 -is:liked"))
  ```

- **Try it in a real player.** VLC's UPnP browser is the quickest check, then the headset.
