"""Shared constants: file types, UPnP identifiers, auto-tag tokens and the player's top-level folders."""

import platform

# File extensions we treat as videos, and the MIME type we report for each.
# Players use the MIME type to decide whether (and how) they can play a file.
VIDEO_MIME = {
    ".mp4": "video/mp4", ".m4v": "video/mp4", ".mkv": "video/x-matroska",
    ".webm": "video/webm", ".mov": "video/quicktime", ".avi": "video/x-msvideo",
    ".wmv": "video/x-ms-wmv", ".flv": "video/x-flv", ".ts": "video/mp2t",
    ".m2ts": "video/mp2t", ".mts": "video/mp2t", ".mpg": "video/mpeg",
    ".mpeg": "video/mpeg", ".3gp": "video/3gpp",
}

# The 4th field of a DLNA "protocolInfo" string: how a file may be streamed.
#   DLNA.ORG_OP=01   seeking by byte range is supported (HTTP Range requests)
#   DLNA.ORG_CI=0    the file is sent as-is, not converted (transcoded)
#   DLNA.ORG_FLAGS   a 32-digit hex bit field; 017 = streaming transfer mode,
#                    background transfer mode, connection stalling allowed,
#                    DLNA 1.5 version flag
# See docs/05-streaming.md for details.
DLNA_FEATURES = "DLNA.ORG_OP=01;DLNA.ORG_CI=0;DLNA.ORG_FLAGS=01700000000000000000000000000000"

# Sent in the SERVER header of HTTP and SSDP replies: "<OS>/<version> UPnP/1.0 <product>/<version>".
SERVER_ID = f"{platform.system() or 'OS'}/1.0 UPnP/1.0 TagDLNA/1.0"

# UPnP type identifiers ("URNs"). Players search the network for these.
DEVICE_TYPE = "urn:schemas-upnp-org:device:MediaServer:1"
CDS_TYPE = "urn:schemas-upnp-org:service:ContentDirectory:1"   # browse/search the library
CMS_TYPE = "urn:schemas-upnp-org:service:ConnectionManager:1"  # which formats we can send

XML_CONTENT_TYPE = 'text/xml; charset="utf-8"'

# Filename tokens that hint at a VR format -> automatic tag.
# e.g. "beach_8K_180_LR.mp4" -> vr180, 3d-sbs, 8k
VR_TOKENS = {
    "180": "vr180", "vr180": "vr180", "360": "vr360", "vr360": "vr360",
    "sbs": "3d-sbs", "lr": "3d-sbs", "3dh": "3d-sbs",                       # side by side
    "tb": "3d-tb", "ou": "3d-tb", "3dv": "3d-tb", "overunder": "3d-tb",     # top / bottom
    "fisheye": "fisheye", "fisheye190": "fisheye", "mkx200": "fisheye", "mkx220": "fisheye",
    "4k": "4k", "5k": "5k", "6k": "6k", "7k": "7k", "8k": "8k",
}

# The folders players see when they open the server: (object ID, title), in order.
ROOT_CONTAINERS = [
    ("tags", "By Tag"), ("searches", "Saved Searches"), ("liked", "Liked"), ("rated", "By Rating"),
    ("folders", "Folders"),
    ("recent", "Recently Added"), ("all", "All Videos"), ("untagged", "Untagged"),
]
ROOT_TITLES = dict(ROOT_CONTAINERS)
RECENT_LIMIT = 200  # how many videos "Recently Added" shows
NARROW_TITLE = "+ Narrow down by another tag"
