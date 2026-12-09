# Glossary

| Term | Meaning |
|---|---|
| **Action** | A function a UPnP service offers, called with SOAP. E.g. ContentDirectory's `Browse`. |
| **Browse** | The ContentDirectory action players use to list a container's children (`BrowseDirectChildren`) or describe one object (`BrowseMetadata`). [Doc 5](05-content-directory.md) |
| **CDS** | ContentDirectory Service. |
| **CMS** | ConnectionManager Service. |
| **Container** | A folder in the ContentDirectory tree. In the code: `content_tree.Container`. |
| **ContentDirectory** | The MediaServer service that exposes media as a browsable tree. [Doc 5](05-content-directory.md) |
| **ConnectionManager** | The required MediaServer service that lists supported formats. A formality for HTTP-only servers. |
| **Control point** | UPnP's general name for a client that finds and controls devices. A DLNA player is one. |
| **controlURL** | The URL in the device description where a service's SOAP actions are POSTed (`/ctl/ContentDirectory`). |
| **DIDL-Lite** | The XML format describing containers and items in Browse/Search results. [Doc 5](05-content-directory.md#didl-lite-the-folder-listing-format) |
| **DLNA** | Digital Living Network Alliance: the industry group, and the guidelines it published for making UPnP AV devices interoperate. [Doc 1](01-dlna-basics.md) |
| **DMC / DMP / DMR / DMS** | Digital Media Controller / Player / Renderer / Server: the DLNA device roles. TagDLNA is a DMS. |
| **Device description** | The XML document at the SSDP `LOCATION` URL: device name, type, UDN, services. [Doc 4](04-description-and-control.md) |
| **Evented variable** | A state variable whose changes are sent to subscribers (GENA). TagDLNA doesn't send events. |
| **friendlyName** | The device name players display. `--name`. |
| **GENA** | General Event Notification Architecture: UPnP's event subscription mechanism (`SUBSCRIBE`, `NOTIFY` over HTTP). |
| **Item** | A playable object (video) in the ContentDirectory tree. In the code: `content_tree.Item`. |
| **M-SEARCH** | The SSDP message a client multicasts to find devices. [Doc 3](03-discovery-ssdp.md) |
| **max-age** | How long (seconds) an SSDP announcement stays valid. TagDLNA sends 1800 and re-announces every 60. |
| **MIME type** | A file type label like `video/mp4`. Third field of protocolInfo. |
| **Multicast** | Sending one packet to every device that joined a group address. SSDP uses 239.255.255.250:1900. |
| **NOTIFY** | The SSDP message a device multicasts to announce itself (`ssdp:alive`) or leave (`ssdp:byebye`). Also the GENA event message. |
| **NT / NTS** | Notification Type (what is announced) / Notification Sub-Type (`ssdp:alive` or `ssdp:byebye`) in SSDP NOTIFY. |
| **Object ID** | A ContentDirectory object's identifier, chosen by the server. The root is always `"0"`. TagDLNA's scheme: [doc 5](05-content-directory.md#tagdlnas-tree-and-its-object-ids). |
| **protocolInfo** | `protocol:network:mime:dlna-params`, e.g. `http-get:*:video/mp4:DLNA.ORG_OP=01;…`. Tells a player how to fetch and play a resource. [Doc 6](06-streaming.md#protocolinfo) |
| **Range request** | An HTTP request for part of a file (`Range: bytes=1000-`), answered with `206 Partial Content`. How players seek. [Doc 6](06-streaming.md) |
| **Renderer** | A device that plays what a controller tells it to (casting). TagDLNA doesn't talk to renderers. |
| **res** | The `<res>` element of a DIDL-Lite item: the URL of the actual media, with its protocolInfo. |
| **SCPD** | Service Control Protocol Description: XML listing a service's actions and state variables. [Doc 4](04-description-and-control.md#step-2-the-service-descriptions-scpd) |
| **SOAP** | XML-over-HTTP remote procedure call format UPnP uses for actions. [Doc 4](04-description-and-control.md#step-3-calling-an-action-with-soap) |
| **SSDP** | Simple Service Discovery Protocol: HTTP-formatted messages over UDP multicast, for finding devices. [Doc 3](03-discovery-ssdp.md) |
| **ST** | Search Target in an M-SEARCH: what the client is looking for. |
| **State variable** | A named, typed value in a UPnP service. `A_ARG_TYPE_*` ones exist only to give action arguments a type. |
| **SystemUpdateID** | ContentDirectory's change counter; returned as `UpdateID` with every Browse. TagDLNA's `update_id`. [Doc 5](05-content-directory.md#updateid-telling-players-something-changed) |
| **Transcoding** | Converting a video to another format on the fly. TagDLNA never does (`DLNA.ORG_CI=0`). |
| **UDN** | Unique Device Name: `uuid:` + the device's permanent UUID. |
| **UPnP** | Universal Plug and Play: the framework of discovery, description, control and eventing that DLNA builds on. [Doc 1](01-dlna-basics.md) |
| **UPnP AV** | The UPnP device and service types for audio/video: MediaServer, MediaRenderer, ContentDirectory, … |
| **upnp:class** | An object's type in DIDL-Lite: `object.container.storageFolder`, `object.item.videoItem`, … |
| **USN** | Unique Service Name in SSDP: the UDN, plus `::<type>` for each announced type. |
| **WAL** | SQLite's Write-Ahead Log mode: readers keep reading while a write is in progress. |
