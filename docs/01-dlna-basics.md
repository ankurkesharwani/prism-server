# 1. DLNA and UPnP basics

## The problem DLNA solves

You have videos on your computer. You want to watch them on another device (a TV, a phone, a VR headset) over your home Wi-Fi, without copying files around and without typing IP addresses.

For that to work, devices from different companies have to agree on:

1. **How to find each other** on the network.
2. **How to describe themselves** ("I'm a media server called TagDLNA").
3. **How to list what's available** (folders and videos).
4. **How to transfer a video** so it can play and seek.

**DLNA** (Digital Living Network Alliance) is an industry group that, starting in 2003, wrote guidelines so that devices answer these questions the same way. DLNA didn't invent a new protocol. It took an existing one, **UPnP AV**, and pinned down the details (which video formats, which HTTP headers, which optional features are required) so that a Samsung TV and a Sony laptop really do work together.

So when people say "DLNA server", they mean **a UPnP AV MediaServer that follows the DLNA guidelines**. In practice, the words DLNA and UPnP are used almost interchangeably.

## UPnP in one paragraph

**UPnP** (Universal Plug and Play) is a general framework for devices on a local network to discover each other and offer *services*. A UPnP *device* has one or more *services*, and each service has *actions* (functions) you can call over HTTP. A router can offer a "port forwarding" service; a media server offers a "ContentDirectory" service with a "Browse" action. **UPnP AV** (Audio/Video) is the family of UPnP device and service types for media.

UPnP is built from ordinary pieces:

| Piece | Built on | Used for |
|---|---|---|
| SSDP | HTTP-formatted text over **UDP multicast** | Discovery: finding devices |
| Device and service descriptions | **XML** over HTTP | Saying what a device is and what it can do |
| SOAP | **XML** over HTTP POST | Calling actions ("Browse folder X") |
| GENA | HTTP | Events ("the library changed"). TagDLNA accepts subscriptions but doesn't send events |
| The media itself | Plain **HTTP GET** | Streaming the video file |

If you know HTTP, you already know most of UPnP.

## The three roles

UPnP AV defines three kinds of device. One physical device can play several roles.

| Role | Short name | Does what | Examples |
|---|---|---|---|
| **Media Server** | DMS | Has media and lets others browse and fetch it | **TagDLNA**, Plex, Jellyfin, minidlna, a NAS |
| **Media Player** | DMP | Browses a server and plays what you pick | A VR video player on the Quest, VLC, Kodi, a smart TV app |
| **Media Renderer** | DMR | Plays what it's *told* to play by a controller | A smart TV you "cast" to from your phone |

(There's also a *controller*, DMC, which tells a renderer what to play. That's the "cast to TV" scenario.)

**TagDLNA is only a Media Server.** Your VR app is a Media Player: it does the browsing and the playing. TagDLNA never pushes anything to the headset; it only answers questions and serves files.

## The five steps of playing a video

Every DLNA player goes through the same sequence. Each step is covered in detail later; here's the overview with TagDLNA's actual URLs.

```mermaid
sequenceDiagram
    participant P as VR player (Quest)
    participant S as TagDLNA (192.168.1.20)
    Note over P,S: 1. Discovery (SSDP, UDP)
    P->>S: M-SEARCH: any MediaServers? (multicast to 239.255.255.250:1900)
    S-->>P: Yes: LOCATION http://192.168.1.20:8200/description.xml
    Note over P,S: 2. Description (HTTP GET, XML)
    P->>S: GET /description.xml
    S-->>P: I'm "TagDLNA", a MediaServer. ContentDirectory is at /ctl/ContentDirectory
    Note over P,S: 3. Browsing (SOAP over HTTP POST)
    P->>S: POST /ctl/ContentDirectory  Browse(ObjectID="0")
    S-->>P: DIDL-Lite: By Tag, Saved Searches, Liked, …
    P->>S: Browse(ObjectID="tags") … Browse(ObjectID="t:4")
    S-->>P: DIDL-Lite: videos, each with a URL and protocolInfo
    Note over P,S: 4. Streaming (HTTP GET with Range)
    P->>S: GET /media/1/kyoto.mp4  Range: bytes=0-
    S-->>P: 206 Partial Content + video bytes
    Note over P,S: 5. Seeking: just another Range request
    P->>S: GET /media/1/kyoto.mp4  Range: bytes=734003200-
    S-->>P: 206 Partial Content from that point
```

1. **Discovery.** The player shouts "any media servers here?" to a special multicast address every UPnP device listens to. TagDLNA answers with the URL of its description. TagDLNA also announces itself every minute without being asked. → [doc 3](03-discovery-ssdp.md)
2. **Description.** The player downloads an XML file saying what the device is (its name, shown in the player's server list) and where its services live. → [doc 4](04-description-and-control.md)
3. **Browsing.** The player calls the **Browse** action of the **ContentDirectory** service, starting at object `"0"` (the root). The reply lists folders (*containers*) and videos (*items*) in an XML format called **DIDL-Lite**. Opening a folder is another Browse call with that folder's ID. → [doc 5](05-content-directory.md)
4. **Streaming.** Each video in a Browse reply carries a plain HTTP URL. The player GETs it. → [doc 6](06-streaming.md)
5. **Seeking.** When you skip ahead, the player requests the file again from a different byte offset using the standard HTTP `Range` header. The server doesn't need to understand video formats at all; it just sends bytes.

## Key ideas to keep in mind

**The server decides what the folders are.** Players never see your hard drive. They see a tree of *objects* the server makes up. A minimal server mirrors its folders on disk. TagDLNA invents a tree organised by tag, rating and saved search, which is the whole point of the project. → [doc 5](05-content-directory.md)

**Players can only browse, not search or edit.** In theory UPnP has a Search action, and the spec even has actions to create and delete objects. In practice VR players only Browse. That's why TagDLNA moves search and editing to a web page, and turns your searches into *folders* the player can open (Saved Searches, Latest web search).

**The server never transcodes.** Some servers (Plex, for example) convert videos on the fly into formats the player supports. TagDLNA sends files exactly as they are (`DLNA.ORG_CI=0` in the headers means "not converted"). If the player can't decode a codec, it can't play it. This keeps the server tiny and the quality perfect.

**Everything is local and unauthenticated.** UPnP assumes your home network is trusted. There are no passwords anywhere in the protocol. Don't expose the port to the internet.

## Next

[2. Architecture →](02-architecture.md) shows how TagDLNA's code is laid out around these five steps.
