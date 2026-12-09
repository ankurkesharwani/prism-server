# 10. Hands-on: talk to the server yourself

The best way to understand DLNA is to do what a player does, by hand. Every step below works against a running TagDLNA. You need `curl` and `python3`.

Start the server with verbose logging so you can watch each request arrive:

```bash
python3 server.py /path/to/videos -v
```

In the commands below, replace `192.168.1.20` with the address the server prints at startup (`'TagDLNA' is running. Tag videos at http://…`).

```bash
SERVER=http://192.168.1.20:8200
```

## 1. Discovery

Send an M-SEARCH like a player would, and print every reply that arrives within 3 seconds. Other UPnP devices on your network (routers, TVs, speakers) will answer too:

```bash
python3 - <<'EOF'
import socket
sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
sock.settimeout(3)
search = ("M-SEARCH * HTTP/1.1\r\n"
          "HOST: 239.255.255.250:1900\r\n"
          'MAN: "ssdp:discover"\r\n'
          "MX: 2\r\n"
          "ST: urn:schemas-upnp-org:device:MediaServer:1\r\n\r\n")
sock.sendto(search.encode(), ("239.255.255.250", 1900))
try:
    while True:
        data, sender = sock.recvfrom(4096)
        print(f"--- from {sender[0]}\n{data.decode()}")
except socket.timeout:
    pass
EOF
```

Look for the reply with `SERVER: … TagDLNA/1.0` and note its `LOCATION`. Try changing `ST:` to `ssdp:all` to see every device and service on your network.

To watch the *announcements* instead, listen on the multicast group (stop with Ctrl+C):

```bash
python3 - <<'EOF'
import socket, struct
sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
sock.bind(("", 1900))
sock.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP,
                struct.pack("4s4s", socket.inet_aton("239.255.255.250"), socket.inet_aton("0.0.0.0")))
while True:
    data, sender = sock.recvfrom(4096)
    if b"TagDLNA" in data:
        print(f"--- from {sender[0]}\n{data.decode()}")
EOF
```

Restart TagDLNA in another terminal: you'll see `ssdp:byebye` on shutdown and three `ssdp:alive` rounds on startup.

## 2. Description

```bash
curl -s $SERVER/description.xml | python3 -c 'import sys, xml.dom.minidom as m; print(m.parseString(sys.stdin.read()).toprettyxml())'
curl -s $SERVER/ContentDirectory.xml | python3 -c 'import sys, xml.dom.minidom as m; print(m.parseString(sys.stdin.read()).toprettyxml())' | head -60
```

Find the `friendlyName`, the `UDN` (compare it with the `USN` from step 1) and the `controlURL` of ContentDirectory.

## 3. Browsing

Save this helper as `browse.sh`. It sends a real SOAP Browse request and pretty-prints the DIDL-Lite inside the reply:

```bash
#!/bin/sh
# usage: ./browse.sh <ObjectID> [BrowseDirectChildren|BrowseMetadata] [StartingIndex] [RequestedCount]
SERVER=${SERVER:-http://127.0.0.1:8200}
curl -s -X POST "$SERVER/ctl/ContentDirectory" \
  -H 'Content-Type: text/xml; charset="utf-8"' \
  -H 'SOAPACTION: "urn:schemas-upnp-org:service:ContentDirectory:1#Browse"' \
  --data "<?xml version=\"1.0\"?>
<s:Envelope xmlns:s=\"http://schemas.xmlsoap.org/soap/envelope/\" s:encodingStyle=\"http://schemas.xmlsoap.org/soap/encoding/\">
 <s:Body><u:Browse xmlns:u=\"urn:schemas-upnp-org:service:ContentDirectory:1\">
  <ObjectID>$1</ObjectID><BrowseFlag>${2:-BrowseDirectChildren}</BrowseFlag><Filter>*</Filter>
  <StartingIndex>${3:-0}</StartingIndex><RequestedCount>${4:-0}</RequestedCount><SortCriteria></SortCriteria>
 </u:Browse></s:Body></s:Envelope>" |
python3 -c '
import sys, re, html, xml.dom.minidom
reply = sys.stdin.read()
result = re.search(r"<Result>(.*)</Result>", reply, re.S)
if not result:
    print(reply); sys.exit()
print(xml.dom.minidom.parseString(html.unescape(result.group(1))).toprettyxml(indent="  "))
for name in ("NumberReturned", "TotalMatches", "UpdateID"):
    print(name, re.search(f"<{name}>(\\d+)", reply).group(1))'
```

Then walk the tree like a player:

```bash
chmod +x browse.sh
export SERVER
./browse.sh 0                    # the root: By Tag, Saved Searches, Liked, …
./browse.sh tags                 # every tag; note the ids, e.g. t:4
./browse.sh t:4                  # videos with that tag, plus "+ Narrow down" (n:4)
./browse.sh n:4                  # the other tags you could add
./browse.sh t:4,5                # videos with both tags
./browse.sh all 0 2 2            # paging: 2 videos starting at index 2
./browse.sh t:4 BrowseMetadata   # the container itself; note its parentID
./browse.sh t:99999              # a SOAP fault: error 701, no such object
```

Things to try:

- Add a tag on the web page and browse again: `UpdateID` has gone up.
- Search for something on the web page, then `./browse.sh s:last`.
- Folders: `./browse.sh folders`, then copy a `d:…` id. Decode it with `python3 -c 'import base64; print(base64.urlsafe_b64decode("VHJhdmVs" + "=="))'`.

## 4. Streaming

Take a `<res>` URL from a Browse result:

```bash
URL=$SERVER/media/1/whatever.mp4
curl -s -I $URL                                   # HEAD: size, type, DLNA headers
curl -s -D- -o /dev/null -H 'Range: bytes=0-99' $URL      # first 100 bytes → 206
curl -s -D- -o /dev/null -H 'Range: bytes=-100' $URL      # last 100 bytes
curl -s -D- -o /dev/null -H 'Range: bytes=999999999999-' $URL   # past the end → 416
curl -s -H 'Range: bytes=4-11' $URL | xxd         # MP4 files show "ftyp" here
```

You can also hand the URL to VLC (*Media → Open Network Stream*) and seek around while watching the `-v` log: every seek is a new Range request.

## 5. The JSON API

```bash
curl -s $SERVER/api/state | python3 -m json.tool | head -30
curl -s "$SERVER/api/videos?q=rating:%3E%3D4%20sort:rating" | python3 -m json.tool | head -30
curl -s -X POST $SERVER/api/rate -d '{"ids":[1],"rating":5}'
curl -s -X POST $SERVER/api/rate -d '{"ids":[1],"rating":9}'     # 400 with a message
```

## Tools worth having

| Tool | Use |
|---|---|
| **VLC** | Has a UPnP browser (*View → Playlist → Local Network → Universal Plug'n'Play*); a quick way to check the server works without the headset |
| **Wireshark** | Capture filter `udp port 1900` shows all SSDP traffic; `tcp port 8200` shows SOAP and HTTP |
| **gupnp-av-cp** (Linux, package `gupnp-tools`) | A UPnP control point GUI that shows every device, service and action, and can call them |
| `python3 server.py … -v` | Logs every HTTP request, every SOAP action with its arguments, and every M-SEARCH |

## Next

[11. Extending TagDLNA →](11-extending.md)
