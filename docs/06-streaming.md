# 6. Streaming video

**Code:** `Handler.serve_media()` in `core/http_server.py`, `DLNA_FEATURES` in `core/constants.py`, `core/thumbnails.py`

Once the player has picked a video from a Browse result, it has a URL like `http://192.168.1.20:8200/media/2/beach.mkv`. Playing it is plain HTTP. There's no special streaming protocol.

## The media URL

```
/media/<video id>/<file name>
```

Only the ID matters; `serve_media()` looks the video up by ID and ignores the rest. The file name is there because some players look at the end of the URL to guess the file type. Because the ID is stable across renames and moves (see [doc 7](07-library.md#move-detection)), a player's "continue watching" list keeps working after you reorganise folders.

## Range requests: how seeking works

A video file can be gigabytes. Players don't download it first; they read it as they play, and seeking means jumping to a different position in the file. Both are done with the standard HTTP **`Range`** header:

```http
GET /media/1/kyoto_8K_180_LR.mp4 HTTP/1.1
Range: bytes=1000-
```

"Send me everything from byte 1000." TagDLNA's reply (captured):

```http
HTTP/1.1 206 Partial Content
Server: Linux/1.0 UPnP/1.0 TagDLNA/1.0
Content-Type: video/mp4
Content-Length: 4000
Accept-Ranges: bytes
Content-Range: bytes 1000-4999/5000
transferMode.dlna.org: Streaming
contentFeatures.dlna.org: DLNA.ORG_OP=01;DLNA.ORG_CI=0;DLNA.ORG_FLAGS=01700000000000000000000000000000
```

- **206 Partial Content** (instead of 200) says "here's the part you asked for".
- **`Content-Range: bytes 1000-4999/5000`**: which bytes these are, out of how many.
- **`Accept-Ranges: bytes`** advertises that ranges are supported. Players check this before allowing seeking.

The player works out which byte offset corresponds to a time position itself, using the video file's index (the `moov` atom in MP4, cues in MKV). The server knows nothing about video formats; it only sends bytes.

`serve_media()` handles the three forms of range:

| Header | Meaning | Bytes sent |
|---|---|---|
| `bytes=1000-` | from 1000 to the end | 1000 … size−1 |
| `bytes=1000-1999` | an exact slice | 1000 … 1999 (capped at the end of the file) |
| `bytes=-500` | the last 500 bytes | size−500 … size−1 |
| start beyond the end, or start > end | invalid | **416 Range Not Satisfiable** |
| no header | the whole file | **200** with everything |

Players often probe the *end* of a file first (`bytes=-…`), because some MP4 files keep their index at the end.

`HEAD` requests get the same headers with no body; players use them to learn the size and type.

### Sending the bytes efficiently

```python
with open(full_path, "rb") as file:
    self.wfile.flush()
    self.connection.sendfile(file, offset=first_byte, count=length)
```

`socket.sendfile()` uses the operating system's `sendfile` call: the kernel copies straight from the file to the network socket without passing the data through Python. Serving a high-bitrate 8K VR video takes almost no CPU.

Each stream runs on its own thread (`ThreadingHTTPServer`), so playing a video doesn't block browsing.

## protocolInfo

Every `<res>` in a Browse result, and the `contentFeatures.dlna.org` header, carry a **protocolInfo** string. It has four fields separated by colons:

```
http-get : * : video/mp4 : DLNA.ORG_OP=01;DLNA.ORG_CI=0;DLNA.ORG_FLAGS=01700000000000000000000000000000
   │       │      │         └─ 4. DLNA parameters: how it can be streamed
   │       │      └─ 3. MIME type: what it is
   │       └─ 2. network: * = any
   └─ 1. protocol: fetch with HTTP GET
```

Players use the MIME type (from `VIDEO_MIME` in `constants.py`) to decide whether they can play the file at all, and the fourth field to decide *how*.

### The fourth field, decoded

| Parameter | Value | Meaning |
|---|---|---|
| `DLNA.ORG_OP` | `01` | Two flags. First digit: seeking by *time* (`TimeSeekRange.dlna.org` header) not supported. Second digit: seeking by *byte range* supported. |
| `DLNA.ORG_CI` | `0` | *Conversion indicator*: the file is sent as-is, not transcoded |
| `DLNA.ORG_FLAGS` | `0170…` | 32 hex digits of bit flags; only the first 8 are used |

`DLNA.ORG_FLAGS=01700000…` in binary sets four bits:

| Bit | Hex | Flag | Meaning |
|---|---|---|---|
| 24 | `0x01000000` | streaming transfer mode | can be played while it downloads |
| 22 | `0x00400000` | background transfer mode | can also be downloaded/copied |
| 21 | `0x00200000` | connection stall | the player may pause reading and the connection stays open |
| 20 | `0x00100000` | DLNA v1.5 | these flags follow DLNA 1.5 |

Many players don't care about these details, but some (especially TVs) refuse to play or seek without them, so it's worth sending the standard values.

A full DLNA server can also add `DLNA.ORG_PN` (*profile name*, e.g. `AVC_MP4_MP_HD_1080i_AAC`) to declare the exact codec profile. Working that out means inspecting the file's codecs, so TagDLNA omits it, which DLNA allows.

### The transferMode header

`transferMode.dlna.org: Streaming` tells the player this is a real-time stream rather than a background download. Some players send this header in their request and expect it echoed back.

## Thumbnails

**Code:** `core/thumbnails.py`, `Handler.serve_thumbnail()`

When ffmpeg is installed, each item in a Browse result gets:

```xml
<upnp:albumArtURI dlna:profileID="JPEG_TN">http://192.168.1.20:8200/thumb/2.jpg</upnp:albumArtURI>
```

and the web UI uses the same `/thumb/<id>.jpg` URL.

`Thumbnailer.get(video, full_path)`:

1. Looks for `<cache dir>/<id>_<size>.jpg`. Including the file size means a changed file gets a fresh thumbnail.
2. Otherwise runs ffmpeg to grab one frame 30 seconds in (falling back to 3 s and 0 s for short clips), scaled to 320 px wide.
3. For 3D and VR videos (known from their automatic tags) it **crops first**: the left eye of side-by-side video, the top eye of top/bottom video, and the middle of 180°/360° video where distortion is lowest. Otherwise you'd get a squashed double image.
4. Writes to a temporary file and renames it into place, so a half-written JPEG is never served.

A semaphore allows at most two ffmpeg processes at once, so opening a folder with 200 videos doesn't start 200 ffmpegs. Videos ffmpeg can't handle are remembered in `failed` and not retried until restart.

## Why formats sometimes don't play

TagDLNA sends files untouched. If the player can't decode the codec (common with H.265/HEVC in older players, or WMV/AVI in VR players), it can't play it, and nothing on the server side changes that. Servers like Plex solve this by **transcoding** (converting on the fly with ffmpeg), at the cost of heavy CPU use and some quality. TagDLNA deliberately doesn't.

The same applies to the web UI's built-in player: browsers reliably play MP4 (H.264) and WebM only.

## Next

[7. The library →](07-library.md)
