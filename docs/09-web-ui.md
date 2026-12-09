# 9. The web UI

**Code:** `frontend/` (React + Vite), `core/api.py` (JSON API), `core/static.py` (serving it)

DLNA players can only browse. Everything else (tagging, rating, searching, deleting) happens on a web page served by the same Python process, at `http://<computer>:8200/`. It works in the Quest's browser too.

## How the pieces connect

```mermaid
flowchart LR
    subgraph Build[Build time: npm run build]
        SRC[frontend/src/*.jsx] -- Vite --> DIST[frontend/dist/<br/>index.html<br/>assets/index-HASH.js<br/>assets/index-HASH.css]
    end
    subgraph Run[Run time: server.py]
        STATIC[static.py<br/>StaticFiles] --> DIST
        API[api.py<br/>WebApi] --> LIB[Library]
    end
    Browser -- "GET /, /assets/…" --> STATIC
    Browser -- "GET/POST /api/…" --> API
    Browser -- "GET /media/…, /thumb/…" --> MEDIA[same endpoints<br/>players use]
```

- **React** builds the page out of components. **Vite** is the build tool: it turns the JSX source into plain JavaScript and CSS files in `frontend/dist`.
- **Python serves the built files.** There's no Node.js at run time. `StaticFiles.resolve()` maps URL paths to files in `dist/`, refuses paths that escape it (`/../server.py`), and falls back to `index.html` for unknown extension-less paths.
- **Caching:** Vite puts a hash of each file's content in its name (`index-f7kjXky3.js`), so files under `assets/` can be cached forever (`immutable`). `index.html` is sent with `no-cache` so a new build is picked up on reload.
- If `dist/` doesn't exist yet, every page shows instructions to build it, and DLNA keeps working.

## The JSON API

All defined in `core/api.py` (`WebApi`), called from `frontend/src/api.js`.

| Request | Body / query | Reply |
|---|---|---|
| `GET /api/state` | | `{name, thumbs, allowDelete, tags:[{name,count}], rules:[{folder,tag}], searches:[{id,name,query}], folders:[…], videos, trash?}` |
| `GET /api/videos` | `?q=<query>&offset=0&limit=200` | `{total, ids:[all matching ids], items:[videos on this page]}` |
| `POST /api/tags` | `{ids:[…], add:[…]}` or `{ids, remove:[…]}` | `{ok:true}` |
| `POST /api/rate` | `{ids, rating: 0-5}` and/or `{ids, liked: -1/0/1}` | `{ok:true}` |
| `POST /api/rules` | `{folder, tag, action:"add"/"remove"}` | `{ok:true}` |
| `POST /api/searches` | `{name, query}` or `{id, delete:true}` | `{ok:true}` |
| `POST /api/rescan` | `{}` | `{videos, added, moved, changed, removed, seconds}` |
| `POST /api/delete` | `{ids}` (needs `--allow-delete`) | `{deleted, failed:[paths]}` |
| `POST /api/trash/empty` | `{}` (needs `--allow-delete`) | `{videos, bytes}` |

A video in `items`:

```json
{"id": 1, "path": "Travel/Japan/kyoto_8K_180_LR.mp4", "title": "kyoto_8K_180_LR", "size": 5000,
 "tags": [{"name": "3d-sbs", "auto": true}, {"name": "favourite", "auto": false}],
 "rating": 5, "liked": 1}
```

Errors are **HTTP 400** with a plain-text message (e.g. `Bad request: rating must be a whole number from 0 to 5`). `api.js` throws it as an `Error` and the UI shows it as a toast.

Two details:

- **`ids` holds every match, `items` only one page.** "Select all results" can then select 5,000 videos without loading all of them.
- **`GET /api/videos` with a non-empty `q` and `offset=0` stores it as the latest search** (`Library.set_last_search`). That's what feeds the player's *Latest web search* folder.

## The React app

```
frontend/src/
  main.jsx                mounts <App> into index.html's <div id="root">
  App.jsx                 all state and all actions
  api.js                  fetch wrapper for the JSON API
  filters.js              filter panel state → search terms
  utils.js                storage (safe localStorage), formatSize, plural
  styles.css              all styles (colour variables at the top)
  hooks/
    useToast.js           a message that hides itself
    useArrowSeek.js       ← / → skipping with growing steps
  components/
    Header.jsx            search box, Filters, Save search, Rescan
    FilterPanel.jsx       sort/rating/like/folder/tag filters + active filter chips
    Sidebar.jsx           tag cloud, folder rules, saved searches, trash
    BulkBar.jsx           actions on selected videos
    VideoList.jsx         results bar + list/grid of cards
    VideoCard.jsx         one video
    Player.jsx            full-screen player
    Rating.jsx            stars and 👍 / 👎
    TagChip.jsx, TagInput.jsx, Toast.jsx
```

### One owner for state

`App.jsx` owns every piece of state and every function that talks to the server. Components get data through props and report clicks through `on…` callbacks. You never have to wonder which component changed something; it was always `App`.

```mermaid
flowchart TD
    App[App.jsx<br/>overview, query, filters, results,<br/>selectedIds, playingId…]
    App -- props --> Header & Sidebar & FilterPanel & VideoList & Player
    VideoList -- props --> VideoCard
    VideoCard -. "onRate(id, {rating})" .-> App
    App -- "api.rate()" --> Server[(Python API)]
```

The data flow after most actions is "change on the server, then `refresh()`" (re-fetch `/api/state` and `/api/videos`). It's simple and always correct. Ratings are the exception: they patch the one video in place, because clicking stars should feel instant.

### Patterns worth knowing

- **Refs next to state.** `queryRef`, `filtersRef` and `itemsRef` mirror state values. Callbacks wrapped in `useCallback` keep the variables from when they were created, so they read the refs to see current values.
- **Out-of-order responses.** When you type fast, several searches are in flight. Each gets a number (`latestSearchNumber`) and only the newest may update the list.
- **Debounced search.** Typing waits 300 ms after the last keystroke (`SEARCH_DEBOUNCE_MS`); filter clicks search immediately.
- **`guard(action)`** wraps an async action so errors become toasts, and resolves to `true`/`false` so inputs know whether to clear.
- **`React.memo` on `VideoCard`.** With hundreds of cards, only the cards whose props changed re-render. That works because `App` passes stable `useCallback` functions down.

### The player

`Player.jsx` plays the same `/media/<id>/…` URL as DLNA players, in an HTML `<video>` element. Things it adds:

- **Resume:** the position is saved to `localStorage` every 4 s and when you switch videos, and restored on `loadedmetadata` (when the duration is known). The `src` is set by hand in an effect, so the cleanup can save the old video's position before the element switches.
- **Arrow keys** (`useArrowSeek.js`): ← / → skip 10 s; pressing again within a second skips 20 s, then 30 s… The listener runs in the *capture* phase on `window` and calls `preventDefault()`, so the browser's built-in video controls don't also seek.
- **Autoplay next, Prev/Next** through the current results, rating, tagging and deleting while watching.

## Developing the UI

```bash
python3 server.py /path/to/videos     # terminal 1: the API on :8200
cd frontend && npm run dev            # terminal 2: Vite dev server with hot reload
```

Vite serves the React source directly and reloads the browser when you save a file. Its config (`vite.config.js`) **proxies** `/api`, `/media` and `/thumb` to `localhost:8200` (or `$TAGDLNA_URL`), so the page talks to the real server. Run `npm run build` (or `./install`) when done so `server.py` serves the new version.

## Next

[10. Hands-on: explore with curl →](10-hands-on.md)
