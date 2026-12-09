# 2. Architecture

This page shows how TagDLNA is put together: which module does what, how a request flows through them, and what runs on which thread.

## The big picture

TagDLNA is **one Python process** that does three jobs:

1. **Announces itself** on the network (SSDP, UDP port 1900).
2. **Serves DLNA players**: device description, Browse requests, video files (HTTP, TCP port 8200).
3. **Serves the web UI**: the React app and its JSON API, on the same HTTP port.

Both DLNA players and the web UI end up reading and changing the same **Library**: a SQLite database plus the media folder on disk.

```mermaid
flowchart TB
    subgraph Clients
        Player[DLNA player]
        Browser[Browser running the React app]
    end

    subgraph Process[python3 server.py]
        direction TB
        SSDP[ssdp.py<br/>SSDP<br/>UDP 1900]
        HTTP[http_server.py<br/>Handler: routes every HTTP request<br/>TCP 8200]

        subgraph DLNA[DLNA side]
            MS[dlna.py<br/>MediaServer<br/>SOAP actions]
            CT[content_tree.py<br/>ContentTree<br/>virtual folders]
            UPNP[upnp.py<br/>XML builders]
        end

        subgraph Web[Web side]
            API[api.py<br/>WebApi<br/>JSON endpoints]
            STATIC[static.py<br/>StaticFiles<br/>frontend/dist]
        end

        LIB[library.py<br/>Library]
        SEARCH[search.py<br/>query language]
        THUMB[thumbnails.py<br/>Thumbnailer]
        DB[(SQLite<br/>tagdlna.db)]
        FS[(Media folder)]
    end

    Player -. discovery .-> SSDP
    Player --> HTTP
    Browser --> HTTP
    HTTP --> MS
    HTTP --> API
    HTTP --> STATIC
    HTTP -- /media, /thumb --> LIB
    HTTP --> THUMB
    MS --> CT --> LIB
    MS --> UPNP
    API --> LIB
    LIB --> SEARCH
    LIB --> DB
    LIB --> FS
    THUMB --> FS
```

## Modules

| Module | Class / main function | Responsibility | Knows about |
|---|---|---|---|
| `server.py` | `main()` | Parse options, create every object, start threads | everything (it's the wiring) |
| `core/ssdp.py` | `SSDP` | Answer discovery searches; announce every 60 s | the network only |
| `core/http_server.py` | `Handler`, `make_server()` | Route each HTTP request; stream media with Range support; parse SOAP | all the services below |
| `core/dlna.py` | `MediaServer` | Implement the ContentDirectory and ConnectionManager actions | `ContentTree`, `upnp` |
| `core/content_tree.py` | `ContentTree`, `Container`, `Item` | Turn object IDs like `t:3,7` into folder listings | `Library` |
| `core/upnp.py` | `device_description()`, `render_didl()`, `soap_envelope()` … | Build every XML document; no I/O | nothing (pure functions) |
| `core/api.py` | `WebApi` | JSON endpoints for the web UI | `Library`, `Thumbnailer` |
| `core/static.py` | `StaticFiles` | Serve `frontend/dist`, with single-page-app fallback | the filesystem |
| `core/library.py` | `Library` | Database, scanning, tags, ratings, trash, queries | SQLite, the media folder, `search` |
| `core/search.py` | `parse_query()`, `matches()`, `sort_videos()` | The search language | nothing (pure functions) |
| `core/thumbnails.py` | `Thumbnailer` | Run ffmpeg, cache JPEGs | ffmpeg |
| `core/constants.py` | | MIME types, UPnP type names, VR tokens, root folders | |
| `core/util.py` | | Escaping, base64, `guess_ip()`, exception types | |

Two design rules hold the code together:

- **Only `Library` touches the database.** Everything else asks the Library. This is why there's a single place to look for "how are tags stored" and a single lock that keeps writes from interleaving.
- **XML building is separate from logic.** `upnp.py` turns plain Python objects (`Container`, `Item`, dicts) into XML strings. `content_tree.py` decides *what* is in a folder without knowing anything about XML. You can read either one without the other.

## Startup

`server.py` builds the objects in dependency order:

```python
library = Library(args.media, args.db, folder_tags=..., vr_tags=...)  # opens/creates the DB
thumbnailer = make_thumbnailer(args, library)                       # None without ffmpeg
ctx = Context(library=library,
              media_server=MediaServer(library, args.name, thumbnailer),
              api=WebApi(library, args.name, thumbnailer, allow_delete=...),
              static=StaticFiles(args.web_dir), ip=ip, port=args.port, thumbnailer=thumbnailer)
httpd = make_server(ctx)               # binds TCP 8200; ctx is attached to it
SSDP(ip, args.port, f"uuid:{ctx.media_server.uuid}").start()
start_background_scanner(library, args.rescan)
httpd.serve_forever()
```

`Context` is a small dataclass that bundles everything a request handler needs. Python's `http.server` creates a new `Handler` object for every request, so the handler reaches shared objects through `self.server.ctx`.

The **device UUID** comes from the database (`Library.device_uuid()`): it's created once and reused forever. Players remember servers by this ID, so if it changed on every restart, they'd see a "new" server each time.

## Threads

| Thread | Started by | Does |
|---|---|---|
| main | `server.py` | `httpd.serve_forever()`: accepts connections |
| one per HTTP connection | `ThreadingHTTPServer` | Handles requests on that connection; a video stream can run for an hour |
| SSDP listener | `SSDP.start()` | Blocks on `recvfrom()` waiting for M-SEARCH packets |
| SSDP announcer | `SSDP.start()` | Sends NOTIFY at startup (3×) and every 60 s |
| scanner | `start_background_scanner()` | Scans at startup and every `--rescan` minutes |

All of them are *daemon* threads, so Ctrl+C ends the process without waiting for them.

Concurrency is kept simple:

- **Every database operation opens its own short-lived SQLite connection** (`with library.db() as conn:`). SQLite connections can't be shared between threads safely, and opening one is cheap.
- **Writes also take `library.lock`** (a re-entrant lock), so a scan can't interleave with, say, someone adding a tag.
- The database runs in **WAL mode**, so readers (Browse requests) keep working while a write is in progress.

## Following a request

Here's what happens when a player opens the "By Tag" folder, file by file:

```mermaid
sequenceDiagram
    participant P as Player
    participant H as http_server.Handler
    participant M as dlna.MediaServer
    participant T as content_tree.ContentTree
    participant L as library.Library
    participant U as upnp

    P->>H: POST /ctl/ContentDirectory<br/>(SOAP: Browse ObjectID="tags")
    H->>H: route() → handle_soap("cds")<br/>parse XML → action="Browse", args={ObjectID: "tags", …}
    H->>M: handle_action("cds", "Browse", args, base_url)
    M->>T: children("tags")
    T->>L: tag_counts(conn)
    L-->>T: [(4, "travel", 2), (5, "japan", 1), …]
    T-->>M: [Container("t:4", "tags", "travel (2)", 2), …]
    M->>U: render_didl(entries, base_url)
    U-->>M: "<DIDL-Lite>…</DIDL-Lite>"
    M-->>H: {Result, NumberReturned, TotalMatches, UpdateID}
    H->>U: soap_envelope("Browse", CDS_TYPE, output)
    H-->>P: 200 OK, SOAP XML
```

And when the web UI adds a tag:

```mermaid
sequenceDiagram
    participant B as React app
    participant H as http_server.Handler
    participant A as api.WebApi
    participant L as library.Library
    B->>H: POST /api/tags {"ids":[1], "add":["favourite"]}
    H->>A: post("/api/tags", body)
    A->>L: add_tags([1], ["favourite"])
    L->>L: INSERT tag, link it as 'manual', bump update_id
    A-->>H: {"ok": true}
    H-->>B: 200 JSON
    B->>H: GET /api/state, GET /api/videos?q=…  (refresh)
```

The `update_id` bump matters: it's the ContentDirectory's `SystemUpdateID`, and players that pay attention to it know their cached folder listings are now stale. → [doc 5](05-content-directory.md#updateid-telling-players-something-changed)

## URL map

Everything is served from one port. `Handler.route()` in `core/http_server.py` checks paths in this order:

| Method | Path | Handled by | For |
|---|---|---|---|
| GET | `/description.xml` | `MediaServer.description()` | players |
| GET | `/ContentDirectory.xml`, `/ConnectionManager.xml` | `upnp.CDS_SCPD`, `CMS_SCPD` | players |
| GET/HEAD | `/media/<id>/<anything>` | `Handler.serve_media()` | players and browser |
| GET | `/thumb/<id>.jpg` | `Handler.serve_thumbnail()` | players and browser |
| GET | `/api/state`, `/api/videos` | `WebApi` | browser |
| GET | anything else not under `/api/` | `Handler.serve_static()` | browser |
| POST | `/ctl/ContentDirectory`, `/ctl/ConnectionManager` | `Handler.handle_soap()` | players |
| POST | `/api/…` | `WebApi.post()` | browser |
| SUBSCRIBE / UNSUBSCRIBE | `/evt/…` | accepted, no events sent | players |

## Error handling

`Handler.route()` wraps everything:

- Client disconnects (`BrokenPipeError` and friends) are ignored. A player closing a stream mid-video is normal.
- `ApiError`, `ValueError` and `KeyError` become **400 Bad Request** with the message as the body. The web UI shows it as a toast.
- SOAP errors use UPnP's own format (`soap_fault()`), with HTTP 500 as the spec requires: **701** no such object, **402** invalid arguments, **401** unknown action.
- Anything else is logged with a traceback and returns **500**.

## Next

[3. Discovery with SSDP →](03-discovery-ssdp.md)
