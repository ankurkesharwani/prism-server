# TagDLNA documentation

These docs explain **how DLNA works** and **how TagDLNA implements it**, starting from zero. You don't need to know anything about DLNA, UPnP or media servers to follow them.

TagDLNA is small: about 2,000 lines of heavily commented Python using only the standard library, plus a React web UI. That makes it a good way to learn DLNA, because every part of the protocol is implemented in code you can read in an afternoon.

## Reading order

| # | Document | What you'll learn |
|---|---|---|
| 1 | [DLNA and UPnP basics](01-dlna-basics.md) | What DLNA is, the roles (server, player, renderer), and the five steps every player goes through to play a video |
| 2 | [Architecture](02-architecture.md) | How TagDLNA is organised: the modules, how a request travels through them, threads, startup |
| 3 | [Discovery with SSDP](03-discovery-ssdp.md) | How a player on the Quest finds the server without being told its address |
| 4 | [Describing the device](04-description-and-control.md) | The XML description documents and SOAP, the "remote procedure call" format UPnP uses |
| 5 | [The ContentDirectory](05-content-directory.md) | Browse, object IDs, DIDL-Lite, paging: how players get folder listings. The heart of a media server |
| 6 | [Streaming video](06-streaming.md) | Serving the video file: HTTP Range requests, DLNA headers, `protocolInfo`, thumbnails |
| 7 | [The library](07-library.md) | The SQLite database, scanning, move detection, automatic tags, ratings, trash |
| 8 | [Search and filters](08-search-and-filters.md) | The search language, how filters become search terms, saved searches in the player |
| 9 | [The web UI](09-web-ui.md) | The React app, the JSON API it uses, and how the two sides share the library |
| 10 | [Hands-on: explore with curl](10-hands-on.md) | Talk to the server yourself, step by step, the way a player does |
| 11 | [Extending TagDLNA](11-extending.md) | Recipes: add a folder to the player, a search term, an API endpoint |
| – | [Glossary](glossary.md) | Every acronym and term in one place |

If you're short on time, read **1**, **2** and **5**, then try **10**.

## The project in one picture

```mermaid
flowchart LR
    subgraph LAN[Your home network]
        Quest[VR player on the Quest<br/>DLNA client]
        Browser[Web browser<br/>React UI]
        subgraph PC[Your computer: python3 server.py /videos]
            SSDP[SSDP<br/>UDP 1900]
            HTTP[HTTP server<br/>TCP 8200]
            Lib[(Library<br/>SQLite + media folder)]
        end
    end
    Quest -- "1. Who's out there? (multicast)" --> SSDP
    SSDP -- "2. I'm at http://…:8200/description.xml" --> Quest
    Quest -- "3. Browse folders (SOAP)<br/>4. Stream video (HTTP Range)" --> HTTP
    Browser -- "tag, rate, search (JSON API)" --> HTTP
    HTTP --> Lib
```

## Where the code lives

```
server.py              entry point: reads options, builds the pieces, starts them
core/
  ssdp.py              discovery (doc 3)
  upnp.py              XML documents: device description, SCPD, SOAP, DIDL-Lite (docs 4, 5)
  dlna.py              the ContentDirectory and ConnectionManager actions (docs 4, 5)
  content_tree.py      the virtual folder tree players browse (doc 5)
  http_server.py       request routing, media streaming (docs 2, 6)
  thumbnails.py        ffmpeg thumbnails (doc 6)
  library.py           database, scanning, tagging, ratings, trash (doc 7)
  search.py            the search language (doc 8)
  api.py               JSON API for the web UI (doc 9)
  static.py            serves the built web UI (doc 9)
  constants.py, util.py
frontend/src/          the React web UI (doc 9)
```
