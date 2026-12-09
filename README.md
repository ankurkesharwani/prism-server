# Prism

A small DLNA media server that lets you browse your videos **by tag**. The server uses only Python's standard library, with SQLite for tags. The web UI is a React + Vite app in `frontend/`.

📖 **New to DLNA?** The [docs/](docs/README.md) folder explains how DLNA works from scratch and walks through how Prism implements each part: discovery, browsing, streaming, the database and the web UI.

## Install

Requires Python 3.8 or newer and Node.js 20+.

```bash
./install
```

This will:
- Set up a dedicated Python virtual environment in `venv/` and install `requirements.txt` (empty for now; the server uses only the standard library).
- Install the web UI's packages at the exact versions in `frontend/package-lock.json` and build it into `frontend/dist`.
- Tell you if ffmpeg is missing (optional, for thumbnails; see `requirements.txt` for install commands).
- Add this folder to your `$PATH` in `~/.bashrc`, `~/.zshrc` or `~/.config/fish/config.fish`, so you can run `prism-server` from any terminal.

Open a new terminal (or `source` your shell's rc file) afterwards. Run `./install` again after changing the web UI. `./clean` removes the virtual environment, `frontend/node_modules` and `frontend/dist`.

## Run it

```bash
prism-server /path/to/videos [options]
```

This starts the DLNA server and serves the web UI on the same port. (`prism-server` runs `server.py` inside the virtual environment; `python3 server.py ...` works too.)

> 💡 The database defaults to `./prism.db` in the folder you run the command from. Since `prism-server` can be run from anywhere, pass `--db` with a fixed path so your tags always end up in the same file.

> 🔁 **Upgrading from TagDLNA?** Prism was called TagDLNA before. If there's no `prism.db` but there is a `tagdlna.db`, Prism keeps using it (and its `tagdlna-thumbs` folder), and an existing `.tagdlna-trash` folder keeps working until you empty it. Your player sees the same server under its new name.

The folder is scanned **recursively**. Then:

1. Open `http://<your-computer-ip>:8200/` in a browser to tag videos. The Quest's built-in browser works too. The address is printed when the server starts.
2. On the Quest, open your VR player's DLNA / media server section and pick **Prism**.

### Options

| Option | Default | What it does |
|---|---|---|
| `--db FILE` | `./prism.db` | Where tags are stored. Keep this file safe; it holds your manual tags. |
| `--name NAME` | `Prism` | Server name shown in players |
| `--port N` | `8200` | HTTP port |
| `--ip ADDR` | auto | LAN IP to advertise. Set it if the server is found but videos won't play (computers with several network adapters or a VPN). |
| `--rescan MIN` | `10` | Rescan interval in minutes (`0` = only at startup or with the Rescan button) |
| `--no-folder-tags` | | Don't tag videos with their folder names |
| `--no-vr-tags` | | Don't tag VR formats from filenames |
| `--no-thumbs` | | Don't make thumbnails |
| `--ffmpeg PATH` | `ffmpeg` | Where ffmpeg is, if it's not on your PATH |
| `--web-dir DIR` | `frontend/dist` | Built web UI to serve |
| `--allow-delete` | off | Show delete buttons on the web page (see [Deleting videos](#deleting-videos)) |
| `-v` | | Verbose logging (shows every request from the player) |

## Project layout

```
install                   sets up venv, builds the web UI, adds this folder to PATH
clean                     removes venv and web UI build output
prism-server            launcher: runs server.py inside the venv
server.py                 entry point: parses options, wires everything up, runs the server
core/
  constants.py            MIME types, UPnP identifiers, VR filename tokens
  util.py                 small helpers and exception types
  search.py               search query parsing and matching
  library.py              SQLite storage, folder scanning, tagging, queries
  content_tree.py         the DLNA folder tree (By Tag, Folders, Saved Searches, ...)
  upnp.py                 UPnP XML: device description, SCPD, SOAP, DIDL-Lite
  dlna.py                 ContentDirectory / ConnectionManager SOAP actions
  api.py                  JSON API for the web UI
  static.py               serves frontend/dist (with single-page-app fallback)
  http_server.py          HTTP request routing, media streaming, thumbnails
  ssdp.py                 SSDP discovery and announcements
  thumbnails.py           ffmpeg thumbnails
docs/                     how DLNA and this project work (start at docs/README.md)
frontend/                 React + Vite web UI
  src/App.jsx             app state and actions
  src/api.js              API client
  src/components/         Header, Sidebar, BulkBar, VideoList, VideoCard, Player, ...
```

### Working on the web UI

Run the Python server, then start Vite's dev server with hot reload. It proxies `/api`, `/media` and `/thumb` to the Python server on port 8200 (set `PRISM_URL` to change that):

```bash
python3 server.py /path/to/videos
cd frontend && npm run dev     # open the URL Vite prints
```

Run `npm run build` when you're done so `server.py` serves the new version.

## How videos get tags

- **Folder names (automatic):** `Travel/Japan/kyoto.mp4` gets the tags `travel` and `japan`.
- **VR hints in filenames (automatic):** `_180`, `_360`, `_LR`/`_SBS`, `_TB`/`_OU`, `fisheye`, `8K` and similar become `vr180`, `vr360`, `3d-sbs`, `3d-tb`, `fisheye`, `8k`.
- **Folder rules:** on the web page, pick a folder and a tag. Every video in that folder and all its subfolders gets the tag, including videos added later.
- **Manual tags:** add them per video, or select many videos (or "Select all results") and tag them all at once.

Automatic tags are shown in grey and can't be removed one at a time. Turn them off with the options above, or delete the folder rule. Manual tags survive renames and moves: a file that reappears somewhere else with the same name and size keeps its tags.

## Watching in the web browser

The web page is also a video browser and player:

- Click a thumbnail or title to play the video. Use **Prev / Next** to move through the current search results, and tick **Autoplay next** to keep going.
- Press **← / →** to skip back / forward 10 seconds. Press again quickly (within a second) to skip further each time: 10s, then 20s, then 30s, and so on. Pausing for a second or changing direction starts again at 10s.
- Videos resume where you left off. Positions are remembered per browser.
- You can add or remove tags while you watch, from the bar under the video.
- **Rate** videos out of 5 stars and 👍 **like** or 👎 **dislike** them, on each video or under the player. Click the same star again to clear the rating, or the same thumb to undo it. Search with `rating:>=4` or `is:liked`, and in your player browse **Liked** and **By Rating**.
- Switch between **Grid view** and **List view** with the button above the results.

### Deleting videos

Start the server with `--allow-delete` to get delete buttons: 🗑 on each video, **Delete selected** in the selection bar, and **🗑 Delete** in the player, which moves on to the next video. This is handy while watching in VR: switch to the Quest browser, delete, and go back to your player.

Deleted videos aren't erased right away. They're moved to a `.prism-trash` folder inside your media folder, keeping their subfolders. To restore one, move it back out of that folder (its manual tags are lost). **Empty trash** in the sidebar deletes them for good.

Deleting is off by default because the web page has no password: with it on, anyone on your network can delete your videos.

**Thumbnails** need [ffmpeg](https://ffmpeg.org/download.html) installed. They are made the first time you see each video and stored in a `prism-thumbs` folder next to the database. For 3D and VR videos the thumbnail shows one eye, cropped to the centre, so it isn't a stretched double image. DLNA players that show cover art get the same thumbnails. Without ffmpeg everything else still works, with plain tiles instead.

**What plays in the browser:** browsers play MP4 (H.264) and WebM reliably. MKV, AVI, WMV and H.265/HEVC often don't play; the page tells you when that happens, and those files still play in a DLNA player. In the Quest browser, videos play on a flat screen, so 180° and 360° videos look like a distorted flat image there. Use your VR player app for those.

## What you see in the player

```
Prism
├── By Tag
│   └── travel (12)
│       ├── + Narrow down by another tag    → travel + japan → travel + japan + vr180 ...
│       └── (videos)
├── Saved Searches
│   ├── Latest web search: <whatever you last searched on the web page>
│   └── (searches you saved)
├── Liked              (videos you gave a 👍)
├── By Rating
│   ├── 5 stars (3)
│   ├── 4+ stars (10)  (best first)
│   └── ...
├── Folders            (your real folder tree)
├── Recently Added
├── All Videos
└── Untagged
```

**Searching from the headset:** a player's DLNA browser can't take typed searches. Instead, type the search on the web page in the Quest browser, then switch to the player and open *Saved Searches → Latest web search*. Use **Save search** for searches you want to keep.

**Filters:** click **Filters** next to the search box to narrow results without typing:

- **Sort** by title, recently added, highest rated, liked first or largest first.
- **Rating** (e.g. 4 stars & up, or unrated), **Like** (liked, disliked, or hide disliked) and **Folder** (includes subfolders).
- **Tags:** click a tag once to require it (✓), again to exclude it (✕), and a third time to clear it. Clicking a tag on a video or in the sidebar also requires it.

Active filters show as chips above the results; click ✕ on one to remove it. Filters combine with whatever you type in the search box, and **Save search** saves both, so a filtered view can become a folder in your player.

Search syntax (filters are turned into these same terms):

| Search | Finds |
|---|---|
| `kyoto temple` | videos matching all the words (in the path or a tag) |
| `tag:vr180`, `tag:"sunset views"` | an exact tag |
| `rating:5`, `rating:>=4` (or `rating:4+`), `rating:<3` | by stars; `rating:0` is unrated |
| `is:liked`, `is:disliked`, `is:rated`, `is:unrated` | by like / dislike, rated or not |
| `folder:Travel`, `folder:"Travel/Japan"` | videos in a folder and its subfolders |
| `sort:added`, `sort:rating`, `sort:liked`, `sort:size` | order: newest, best rated, liked first, largest (default: title) |
| `-tag:watched`, `-word`, `-is:disliked` | `-` in front of anything excludes it |

Combine them freely, e.g. `tag:vr180 rating:>=4 -is:disliked`, and save the search to get it as a folder in your player.

## Troubleshooting

- **The server doesn't show up in the player:** the computer and the Quest must be on the same network. Allow Python through the firewall (UDP 1900 and TCP 8200). On Windows, choose "Private network" when prompted. In Docker, use `--network host`.
- **The server shows up but videos won't play:** check the `--ip` address. The server sends files as they are, with no transcoding, so the player must support the codec (H.264/H.265 MP4 is the safest).
- **New tags don't appear:** some players cache folder listings. Go back out of the server and in again, or restart the player.
- **Security:** the web page has no password. Anyone on your network can view and edit tags. Don't expose port 8200 to the internet.
