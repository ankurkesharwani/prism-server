# 3. Discovery with SSDP

**Code:** `core/ssdp.py`

## The problem

When you open the media server list in your VR player, how does it know TagDLNA exists, and at which IP address and port? You never typed it in.

The answer is **SSDP**, the Simple Service Discovery Protocol. It's how every UPnP device on a network finds every other one.

## Multicast in 60 seconds

Normally a network packet goes to one address (**unicast**). **Multicast** sends one packet to a *group address*, and every device that has *joined* that group receives it. It only works within the local network, since routers don't forward it to the internet.

SSDP uses the group address **239.255.255.250**, port **1900**, over **UDP**. Every UPnP device listens there. UDP means no connection and no delivery guarantee: packets can be lost, so SSDP repeats itself.

## The messages are HTTP

SSDP messages look exactly like HTTP requests and responses, but they travel in UDP packets instead of TCP connections. There are three kinds.

### 1. M-SEARCH: a player asking

When you open the server list, the player multicasts:

```http
M-SEARCH * HTTP/1.1
HOST: 239.255.255.250:1900
MAN: "ssdp:discover"
MX: 2
ST: urn:schemas-upnp-org:device:MediaServer:1
```

- `ST` (*search target*) says what it's looking for: here, any MediaServer. It could also be `ssdp:all` (everything), `upnp:rootdevice`, a specific service type, or one device's `uuid:…`.
- `MX` is how many seconds responders may wait before answering (randomising replies stops every device answering at the same instant).

### 2. The response: TagDLNA answering

If the `ST` matches something we are, we reply **directly to the player** (unicast), once per matching target. This is a real reply captured from TagDLNA:

```http
HTTP/1.1 200 OK
CACHE-CONTROL: max-age=1800
DATE: Wed, 09 Dec 2026 18:44:24 GMT
EXT:
LOCATION: http://192.168.1.20:8200/description.xml
SERVER: Linux/1.0 UPnP/1.0 TagDLNA/1.0
ST: urn:schemas-upnp-org:device:MediaServer:1
USN: uuid:4b9edd5c-0000-0000-0000-a3c5e702222f::urn:schemas-upnp-org:device:MediaServer:1
Content-Length: 0
```

The two headers that matter:

- **`LOCATION`**: where to get the device description. This is the whole point of discovery: the player now has an HTTP URL and continues over normal TCP. → [doc 4](04-description-and-control.md)
- **`USN`** (*unique service name*): identifies *this* device and target. The player uses it to avoid listing the same server twice.

`CACHE-CONTROL: max-age=1800` means "assume I'm still here for 30 minutes unless you hear otherwise."

### 3. NOTIFY: announcing without being asked

Players that are already open learn about new servers from **NOTIFY** messages, which devices multicast on their own:

```http
NOTIFY * HTTP/1.1
HOST: 239.255.255.250:1900
CACHE-CONTROL: max-age=1800
LOCATION: http://192.168.1.20:8200/description.xml
NT: urn:schemas-upnp-org:device:MediaServer:1
NTS: ssdp:alive
SERVER: Linux/1.0 UPnP/1.0 TagDLNA/1.0
USN: uuid:4b9edd5c-…::urn:schemas-upnp-org:device:MediaServer:1
```

- `NT` (*notification type*) is like `ST` in a search.
- `NTS` (*notification sub-type*) is `ssdp:alive` ("I'm here") or `ssdp:byebye` ("I'm leaving, forget me").

## What TagDLNA announces

A device announces several "targets", each with its own USN. `SSDP.targets` holds TagDLNA's five:

| Target (`NT` / `ST`) | USN | Meaning |
|---|---|---|
| `upnp:rootdevice` | `uuid:X::upnp:rootdevice` | "I'm a top-level UPnP device" |
| `uuid:X` | `uuid:X` | "I'm this specific device" |
| `urn:schemas-upnp-org:device:MediaServer:1` | `uuid:X::urn:…:MediaServer:1` | "I'm a MediaServer" |
| `urn:schemas-upnp-org:service:ContentDirectory:1` | `uuid:X::urn:…:ContentDirectory:1` | "I offer ContentDirectory" |
| `urn:schemas-upnp-org:service:ConnectionManager:1` | `uuid:X::urn:…:ConnectionManager:1` | "I offer ConnectionManager" |

`SSDP.unique_service_name()` builds the USN column.

## How the code works

```mermaid
flowchart LR
    start([SSDP.start]) --> L[_listen_for_searches thread]
    start --> A[_announce_periodically thread]
    L -- "recvfrom() on UDP 1900" --> H{_handle_packet:<br/>M-SEARCH for one<br/>of our targets?}
    H -- yes --> R[unicast 200 OK<br/>with LOCATION to sender]
    H -- no --> L
    A -- "now, +1 s, +2 s,<br/>then every 60 s" --> N[_notify ssdp:alive<br/>multicast, 5 targets]
    stop([SSDP.stop]) --> B[_notify ssdp:byebye]
```

**Listening** (`_listen_for_searches`):

1. Create a UDP socket and set `SO_REUSEADDR` / `SO_REUSEPORT`, because other UPnP software on the same computer (a media app, the OS itself) may also be listening on port 1900.
2. Bind to port 1900 on all interfaces.
3. **Join the multicast group** with `IP_ADD_MEMBERSHIP`, preferably on the LAN interface (`self.ip`). Without this the OS wouldn't deliver multicast packets to us.
4. Loop on `recvfrom()`, passing each packet to `_handle_packet()`.

**Answering** (`_handle_packet`): ignore anything that isn't an `M-SEARCH`; parse the headers; if `ST` is `ssdp:all` answer for all five targets, if it's one of ours answer for that one, otherwise stay silent. Replies go back to the sender's address and port with `sendto()`.

**Announcing** (`_announce_periodically`): send `ssdp:alive` three times a second apart at startup (UDP can drop packets), then every 60 seconds, well inside the 1800-second `max-age`.

**Leaving** (`stop`): send `ssdp:byebye` so players drop us right away instead of waiting 30 minutes.

**Sending multicast** uses a separate socket (`self.sender`) with two options:

- `IP_MULTICAST_TTL = 2`: the packet may cross at most one router. Discovery is meant to stay local.
- `IP_MULTICAST_IF = our IP`: on a computer with several network interfaces (Wi-Fi + Ethernet + VPN), send announcements out of the one players are on.

## The IP address problem

The `LOCATION` URL must contain an address the *player* can reach. `util.guess_ip()` finds the address the OS would use to reach other machines, using a trick: "connecting" a UDP socket sends no packet but makes the OS choose an interface, whose address we read back.

On machines with VPNs or several adapters the guess can be wrong. The player then *finds* the server (multicast went out somewhere) but can't load its description or videos. That's what the `--ip` option is for.

## When discovery fails

| Symptom | Likely cause |
|---|---|
| Server never appears | Firewall blocks UDP 1900 in or out; devices on different networks (guest Wi-Fi); "client isolation" on the router; Docker without `--network host` |
| `Cannot listen on UDP port 1900` in the log | Something else holds the port without `SO_REUSEPORT`. TagDLNA still announces, so players usually still find it |
| Appears but can't be opened | `LOCATION` has the wrong IP (use `--ip`), or TCP 8200 is blocked |

To watch discovery yourself, see [doc 10](10-hands-on.md#1-discovery).

## Next

[4. Describing the device →](04-description-and-control.md)
