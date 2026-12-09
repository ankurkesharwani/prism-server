"""The HTTP server. One port serves everything:

    /description.xml            UPnP device description          (players)
    /ContentDirectory.xml       service descriptions (SCPD)      (players)
    /ConnectionManager.xml
    /ctl/ContentDirectory       SOAP action calls, e.g. Browse   (players, POST)
    /ctl/ConnectionManager
    /evt/...                    event subscriptions (accepted, never sent)
    /media/<id>/<name>          the video file itself, with Range support (players and browser)
    /thumb/<id>.jpg             thumbnail                        (players and browser)
    /api/...                    JSON API                         (web UI)
    anything else               the React web UI from frontend/dist

Python's ThreadingHTTPServer handles each connection in its own thread, so a
long video stream doesn't block everything else.
"""

import json
import logging
import os
import re
import socket
import uuid
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Optional
from urllib.parse import parse_qs, urlparse

from .api import WebApi
from .constants import CDS_TYPE, CMS_TYPE, DLNA_FEATURES, SERVER_ID, VIDEO_MIME, XML_CONTENT_TYPE
from .dlna import MediaServer
from .library import Library
from .static import NOT_BUILT_HTML, StaticFiles
from .thumbnails import Thumbnailer
from .upnp import CDS_SCPD, CMS_SCPD, soap_envelope, soap_fault
from .util import ApiError, NoSuchObject

log = logging.getLogger("tagdlna")

MEDIA_PATH_RE = re.compile(r"^/media/(\d+)(?:/.*)?$")
THUMB_PATH_RE = re.compile(r"^/thumb/(\d+)\.jpg$")
RANGE_RE = re.compile(r"^bytes=(\d*)-(\d*)")


@dataclass
class Context:
    """Everything a request handler needs; attached to the HTTP server as `server.ctx`."""
    library: Library
    media_server: MediaServer
    api: WebApi
    static: StaticFiles
    ip: str
    port: int
    thumbnailer: Optional[Thumbnailer] = None


class Handler(BaseHTTPRequestHandler):
    """Handles one HTTP request. Python creates a new instance per request."""

    protocol_version = "HTTP/1.1"  # keep-alive: players make many requests in a row
    timeout = 300                  # drop connections idle for 5 minutes

    @property
    def ctx(self) -> Context:
        return self.server.ctx

    def version_string(self):
        return SERVER_ID  # the Server: response header

    def log_message(self, format_string, *args):
        log.debug("%s %s", self.address_string(), format_string % args)  # only with -v

    # ------------------------------------------------------------------ helpers

    def base_url(self):
        """"http://host:port" as the client reached us (from the Host header).

        Media URLs we hand out must use an address the player can actually open.
        """
        host = self.headers.get("Host") or f"{self.ctx.ip}:{self.ctx.port}"
        if ":" not in host:
            host = f"{host}:{self.ctx.port}"
        return f"http://{host}"

    def read_body(self):
        length = int(self.headers.get("Content-Length") or 0)
        return self.rfile.read(length) if length > 0 else b""

    def send(self, status, body, content_type, extra_headers=None):
        """Send a complete response. For HEAD requests only the headers are sent."""
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        for name, value in (extra_headers or {}).items():
            self.send_header(name, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def send_json(self, data):
        self.send(200, json.dumps(data), "application/json", {"Cache-Control": "no-store"})

    # ------------------------------------------------------------------ HTTP methods
    # BaseHTTPRequestHandler calls do_<METHOD> for each request.

    def do_GET(self):
        self.route("GET")

    def do_HEAD(self):
        self.route("HEAD")

    def do_POST(self):
        self.route("POST")

    # UPnP event subscriptions. Players subscribe to be told when the library
    # changes. We accept the subscription (some players insist) but never send
    # events; players notice changes via the UpdateID in Browse replies instead.
    def do_SUBSCRIBE(self):
        self.read_body()
        self.send(200, b"", "text/plain", {"SID": f"uuid:{uuid.uuid4()}", "TIMEOUT": "Second-1800"})

    def do_UNSUBSCRIBE(self):
        self.read_body()
        self.send(200, b"", "text/plain")

    def route(self, method):
        url = urlparse(self.path)
        path = url.path
        try:
            if method in ("GET", "HEAD"):
                if path == "/description.xml":
                    return self.send(200, self.ctx.media_server.description(), XML_CONTENT_TYPE)
                if path == "/ContentDirectory.xml":
                    return self.send(200, CDS_SCPD, XML_CONTENT_TYPE)
                if path == "/ConnectionManager.xml":
                    return self.send(200, CMS_SCPD, XML_CONTENT_TYPE)
                match = MEDIA_PATH_RE.match(path)
                if match:
                    return self.serve_media(int(match.group(1)))
                match = THUMB_PATH_RE.match(path)
                if match:
                    return self.serve_thumbnail(int(match.group(1)))
                if path == "/api/state":
                    return self.send_json(self.ctx.api.state())
                if path == "/api/videos":
                    return self.send_json(self.ctx.api.videos(parse_qs(url.query)))
                if not path.startswith("/api/"):
                    return self.serve_static(path)
            elif method == "POST":
                if path == "/ctl/ContentDirectory":
                    return self.handle_soap("cds")
                if path == "/ctl/ConnectionManager":
                    return self.handle_soap("cms")
                if path.startswith("/api/"):
                    body = json.loads(self.read_body() or b"{}")
                    return self.send_json(self.ctx.api.post(path, body))
            self.send(404, "Not found", "text/plain")
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, socket.timeout):
            pass  # the client went away (e.g. a player stopped a video); nothing to do
        except (ApiError, ValueError, KeyError) as error:  # json.loads errors are ValueErrors too
            self.send(400, f"Bad request: {error}", "text/plain")
        except Exception:
            log.exception("Error handling %s %s", method, self.path)
            try:
                self.send(500, "Internal error", "text/plain")
            except Exception:
                pass

    # ------------------------------------------------------------------ UPnP control (SOAP)

    def handle_soap(self, service):
        """Parse a SOAP action call, run it, and send the SOAP reply (or fault).

        A call looks like:
            <s:Envelope><s:Body>
              <u:Browse xmlns:u="urn:...:ContentDirectory:1">
                <ObjectID>0</ObjectID><BrowseFlag>BrowseDirectChildren</BrowseFlag>...
              </u:Browse>
            </s:Body></s:Envelope>
        The element inside Body names the action; its children are the arguments.
        """
        body = self.read_body()
        try:
            envelope = ET.fromstring(body)
            # ElementTree tags look like "{namespace}Body"; compare the part after "}".
            soap_body = next(element for element in envelope.iter() if element.tag.split("}")[-1] == "Body")
            action_element = list(soap_body)[0]
        except Exception:
            return self.send(400, "Malformed SOAP request", "text/plain")
        action = action_element.tag.split("}")[-1]
        args = {child.tag.split("}")[-1]: (child.text or "") for child in action_element}
        log.debug("SOAP %s %s %s", self.client_address[0], action, args)
        try:
            output_args = self.ctx.media_server.handle_action(service, action, args, self.base_url())
        except NoSuchObject:
            return self.send(500, soap_fault(701, "No such object"), XML_CONTENT_TYPE)
        except ValueError:
            return self.send(500, soap_fault(402, "Invalid args"), XML_CONTENT_TYPE)
        if output_args is None:
            return self.send(500, soap_fault(401, "Invalid action"), XML_CONTENT_TYPE)
        service_type = CDS_TYPE if service == "cds" else CMS_TYPE
        self.send(200, soap_envelope(action, service_type, output_args), XML_CONTENT_TYPE)

    # ------------------------------------------------------------------ files

    def serve_static(self, path):
        static = self.ctx.static
        if not static.available:
            return self.send(200, NOT_BUILT_HTML % static.root, "text/html; charset=utf-8")
        resolved = static.resolve(path)
        if not resolved:
            return self.send(404, "Not found", "text/plain")
        file_path, content_type, cache_control = resolved
        with open(file_path, "rb") as file:
            data = file.read()
        self.send(200, data, content_type, {"Cache-Control": cache_control})

    def serve_thumbnail(self, video_id):
        ctx = self.ctx
        video = ctx.library.get_video(video_id) if ctx.thumbnailer else None
        thumbnail_path = ctx.thumbnailer.get(video, ctx.library.full_path(video["path"])) if video else None
        if not thumbnail_path:
            return self.send(404, "No thumbnail", "text/plain")
        with open(thumbnail_path, "rb") as file:
            data = file.read()
        self.send(200, data, "image/jpeg", {"Cache-Control": "max-age=86400"})

    def serve_media(self, video_id):
        """Stream a video file, honouring HTTP Range requests.

        Players (and browsers) seek by asking for a byte range, e.g.
        "Range: bytes=1000000-" means "from byte 1,000,000 to the end". We answer
        206 Partial Content with just that part. See docs/05-streaming.md.
        """
        video = self.ctx.library.get_video(video_id)
        if not video:
            return self.send(404, "Not found", "text/plain")
        full_path = self.ctx.library.full_path(video["path"])
        try:
            file_size = os.path.getsize(full_path)
        except OSError:
            return self.send(404, "File missing", "text/plain")
        file_name = video["path"].rsplit("/", 1)[-1]
        mime_type = VIDEO_MIME.get(os.path.splitext(file_name)[1].lower(), "application/octet-stream")

        # Work out which bytes to send (default: all of them).
        first_byte, last_byte, status = 0, file_size - 1, 200
        range_header = (self.headers.get("Range") or "").strip()
        match = RANGE_RE.match(range_header)
        if match and (match.group(1) or match.group(2)):
            start_text, end_text = match.groups()
            if start_text == "":  # "bytes=-500": the last 500 bytes
                first_byte, last_byte = max(0, file_size - int(end_text)), file_size - 1
            else:                 # "bytes=1000-" or "bytes=1000-1999"
                first_byte = int(start_text)
                last_byte = min(int(end_text), file_size - 1) if end_text else file_size - 1
            if first_byte >= file_size or first_byte > last_byte:
                return self.send(416, b"", "text/plain", {"Content-Range": f"bytes */{file_size}"})
            status = 206
        length = last_byte - first_byte + 1

        self.send_response(status)
        self.send_header("Content-Type", mime_type)
        self.send_header("Content-Length", str(length))
        self.send_header("Accept-Ranges", "bytes")
        if status == 206:
            self.send_header("Content-Range", f"bytes {first_byte}-{last_byte}/{file_size}")
        # DLNA headers: "this is a stream" and the same flags as in the Browse result.
        self.send_header("transferMode.dlna.org", "Streaming")
        self.send_header("contentFeatures.dlna.org", DLNA_FEATURES)
        self.end_headers()
        if self.command == "HEAD" or length <= 0:
            return
        with open(full_path, "rb") as file:
            self.wfile.flush()
            # sendfile() lets the OS copy file -> network directly, without passing through Python.
            self.connection.sendfile(file, offset=first_byte, count=length)


def make_server(ctx, host="0.0.0.0"):
    """An HTTP server listening on all interfaces at ctx.port. Call serve_forever() to run it."""
    ThreadingHTTPServer.allow_reuse_address = True  # restart right away without "address in use"
    httpd = ThreadingHTTPServer((host, ctx.port), Handler)
    httpd.daemon_threads = True  # don't wait for open video streams when shutting down
    httpd.ctx = ctx
    return httpd
