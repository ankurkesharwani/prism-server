#!/usr/bin/env python3
"""
Prism - a small DLNA / UPnP media server that lets you browse videos by tag.

Standard library only (Python 3.8+), tags stored in SQLite.

    python3 server.py /path/to/videos

This starts the DLNA server (SSDP discovery + ContentDirectory) and serves the
React web UI from frontend/dist on the same port. Then:
  * open http://<this-computer-ip>:8200/ in any browser (the Quest browser works)
    to tag videos, tag whole folders recursively, and save searches;
  * in your DLNA player (e.g. a VR video player on Meta Quest) open the
    "Prism" media server and browse By Tag / Saved Searches / Folders.

This file only wires the pieces together; the work is done in core/.
docs/02-architecture.md explains how they fit.
"""

import argparse
import logging
import os
import shutil
import threading
import time

from core.api import WebApi
from core.dlna import MediaServer
from core.http_server import Context, make_server
from core.library import Library
from core.ssdp import SSDP
from core.static import StaticFiles
from core.thumbnails import Thumbnailer
from core.util import guess_ip

log = logging.getLogger("prism")

PROJECT_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_WEB_DIR = os.path.join(PROJECT_DIR, "frontend", "dist")
DEFAULT_DB = "prism.db"
LEGACY_DB = "tagdlna.db"  # the default before the project was renamed from TagDLNA to Prism


def default_db_path():
    """./prism.db, or ./tagdlna.db if only that exists, so tags made before the rename are kept.

    The thumbnail folder is named after the database (tagdlna-thumbs/), so it carries over too.
    """
    if not os.path.exists(DEFAULT_DB) and os.path.exists(LEGACY_DB):
        log.info("Using %s from before the rename to Prism (rename it to %s, and its -thumbs folder, "
                 "whenever you like)", LEGACY_DB, DEFAULT_DB)
        return LEGACY_DB
    return DEFAULT_DB


def parse_args():
    parser = argparse.ArgumentParser(description="DLNA media server that organises videos by tag.")
    parser.add_argument("media", help="folder containing your videos (scanned recursively)")
    parser.add_argument("--db", help="SQLite database file (default: ./prism.db)")
    parser.add_argument("--name", default="Prism", help="server name shown in players (default: Prism)")
    parser.add_argument("--port", type=int, default=8200, help="HTTP port (default: 8200)")
    parser.add_argument("--ip", help="LAN IP address to advertise (auto-detected if omitted)")
    parser.add_argument("--rescan", type=float, default=10, metavar="MINUTES",
                        help="rescan the folder every N minutes; 0 disables (default: 10)")
    parser.add_argument("--no-folder-tags", action="store_true",
                        help="don't auto-tag videos with their folder names")
    parser.add_argument("--no-vr-tags", action="store_true",
                        help="don't auto-tag VR formats from filenames (180, 360, SBS, TB, 8K ...)")
    parser.add_argument("--no-thumbs", action="store_true", help="don't make thumbnails (they need ffmpeg)")
    parser.add_argument("--ffmpeg", default="ffmpeg",
                        help="path to ffmpeg, used for thumbnails (default: ffmpeg)")
    parser.add_argument("--web-dir", default=DEFAULT_WEB_DIR,
                        help="built web UI to serve (default: frontend/dist next to server.py)")
    parser.add_argument("--allow-delete", action="store_true",
                        help="allow deleting videos from the web page (they're moved to a "
                             ".prism-trash folder inside the media folder until you empty it)")
    parser.add_argument("-v", "--verbose", action="store_true", help="log every request")
    args = parser.parse_args()
    if not os.path.isdir(args.media):
        parser.error(f"not a folder: {args.media}")
    return args


def make_thumbnailer(args, library):
    """A Thumbnailer if thumbnails are wanted and ffmpeg is available, else None."""
    if args.no_thumbs:
        return None
    ffmpeg_path = shutil.which(args.ffmpeg)
    if not ffmpeg_path:
        log.info("ffmpeg not found: thumbnails are off (install ffmpeg or pass --ffmpeg PATH)")
        return None
    # prism.db -> prism-thumbs/ next to it
    return Thumbnailer(os.path.splitext(library.db_path)[0] + "-thumbs", ffmpeg_path)


def start_background_scanner(library, interval_minutes):
    """Scan now, then every `interval_minutes` (0 = only this once), in a background thread."""
    def scan_loop():
        while True:
            try:
                library.scan()
            except Exception:
                log.exception("Scan failed")
            if interval_minutes <= 0:
                return
            time.sleep(interval_minutes * 60)

    threading.Thread(target=scan_loop, daemon=True).start()


def main():
    args = parse_args()
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S")

    # Build the pieces. Library is the data; MediaServer and WebApi are two
    # front doors to it (for players and for the browser); the HTTP server routes
    # requests to them; SSDP lets players find the HTTP server.
    db_path = args.db or default_db_path()
    library = Library(args.media, db_path, folder_tags=not args.no_folder_tags, vr_tags=not args.no_vr_tags)
    ip = args.ip or guess_ip()
    thumbnailer = make_thumbnailer(args, library)
    static = StaticFiles(args.web_dir)
    ctx = Context(library=library,
                  media_server=MediaServer(library, args.name, thumbnailer),
                  api=WebApi(library, args.name, thumbnailer, allow_delete=args.allow_delete),
                  static=static, ip=ip, port=args.port, thumbnailer=thumbnailer)

    httpd = make_server(ctx)
    ssdp = SSDP(ip, args.port, f"uuid:{ctx.media_server.uuid}")
    ssdp.start()
    start_background_scanner(library, args.rescan)

    log.info("Media folder: %s", library.root)
    log.info("Database:     %s", library.db_path)
    if args.allow_delete:
        log.info("Deleting is ON: deleted videos go to %s", library.trash_dir)
    if not static.available:
        log.warning("Web UI not built (%s missing). Run: cd frontend && npm install && npm run build",
                    os.path.join(static.root, "index.html"))
    log.info("'%s' is running. Tag videos at http://%s:%d/", args.name, ip, args.port)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        log.info("Shutting down")
    finally:
        ssdp.stop()  # say goodbye so players drop us right away
        httpd.server_close()


if __name__ == "__main__":
    main()
