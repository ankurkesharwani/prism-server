"""The XML documents a UPnP/DLNA media server has to produce.

UPnP is built on XML over HTTP. This module builds all of it as plain strings:

* **Device description** (``/description.xml``): "I am a MediaServer called X,
  and these are my services." The first thing a player downloads after discovery.
* **Service descriptions** (SCPD, ``/ContentDirectory.xml`` etc.): the actions
  each service supports and their arguments. A machine-readable API spec.
* **SOAP envelopes**: the wrapper around every action call and its reply.
* **DIDL-Lite**: the XML dialect describing folders and videos in a Browse reply.

Nothing here talks to the network or the database. See docs/01-dlna-basics.md
for how these pieces fit together.
"""

import os
from urllib.parse import quote

from .constants import CDS_TYPE, CMS_TYPE, DEVICE_TYPE, DLNA_FEATURES, VIDEO_MIME
from .content_tree import Container
from .util import xml_attr, xml_text

# DIDL-Lite uses several XML namespaces: dc (Dublin Core: title), upnp (class, genre,
# album art) and dlna (DLNA-specific attributes like the thumbnail profile).
DIDL_HEAD = ('<DIDL-Lite xmlns="urn:schemas-upnp-org:metadata-1-0/DIDL-Lite/" '
             'xmlns:dc="http://purl.org/dc/elements/1.1/" '
             'xmlns:upnp="urn:schemas-upnp-org:metadata-1-0/upnp/" '
             'xmlns:dlna="urn:schemas-dlna-org:metadata-1-0/">')
DIDL_TAIL = "</DIDL-Lite>"


# --------------------------------------------------------------------------- device description

def device_description(friendly_name, device_uuid):
    """The root device description served at /description.xml.

    The SSDP announcements point players here (their LOCATION header). It names
    the device (friendlyName is what players show), identifies it (UDN) and lists
    its two services with the URLs for their description (SCPDURL), action calls
    (controlURL) and event subscriptions (eventSubURL).
    """
    def service(service_type, service_id, name):
        return (f"<service><serviceType>{service_type}</serviceType>"
                f"<serviceId>urn:upnp-org:serviceId:{service_id}</serviceId>"
                f"<SCPDURL>/{name}.xml</SCPDURL><controlURL>/ctl/{name}</controlURL>"
                f"<eventSubURL>/evt/{name}</eventSubURL></service>")

    return ('<?xml version="1.0" encoding="utf-8"?>'
            '<root xmlns="urn:schemas-upnp-org:device-1-0" xmlns:dlna="urn:schemas-dlna-org:device-1-0">'
            "<specVersion><major>1</major><minor>0</minor></specVersion><device>"
            f"<deviceType>{DEVICE_TYPE}</deviceType><friendlyName>{xml_text(friendly_name)}</friendlyName>"
            "<manufacturer>TagDLNA</manufacturer><modelName>TagDLNA</modelName>"
            "<modelDescription>Tag-based video server</modelDescription><modelNumber>1.0</modelNumber>"
            f"<UDN>uuid:{device_uuid}</UDN><dlna:X_DLNADOC>DMS-1.50</dlna:X_DLNADOC>"
            "<presentationURL>/</presentationURL><serviceList>"
            + service(CDS_TYPE, "ContentDirectory", "ContentDirectory")
            + service(CMS_TYPE, "ConnectionManager", "ConnectionManager")
            + "</serviceList></device></root>")


# --------------------------------------------------------------------------- DIDL-Lite

def render_object(entry, base_url, with_thumbnails=False):
    """One <container> or <item> element for a Browse result.

    entry:    a content_tree.Container or content_tree.Item
    base_url: "http://<host>:<port>" as the player reached us; media links must use
              an address the player can open, so we build them from its request.
    """
    if isinstance(entry, Container):
        return (f'<container id="{xml_attr(entry.id)}" parentID="{xml_attr(entry.parent_id)}" restricted="1" '
                f'searchable="1" childCount="{entry.child_count}"><dc:title>{xml_text(entry.title)}</dc:title>'
                f'<upnp:class>object.container.storageFolder</upnp:class></container>')

    video, parent_id = entry.video, entry.parent_id
    file_name = video["path"].rsplit("/", 1)[-1]
    mime_type = VIDEO_MIME.get(os.path.splitext(file_name)[1].lower(), "video/mp4")
    # The file name at the end of the URL is ignored by the server; it's there
    # because some players look at the URL to guess the file type.
    media_url = f"{base_url}/media/{video['id']}/{quote(file_name)}"
    # Tags are exposed as genres; some players show or filter by genre.
    genres = "".join(f"<upnp:genre>{xml_text(tag)}</upnp:genre>" for tag, _ in video["tags"])
    album_art = (f'<upnp:albumArtURI dlna:profileID="JPEG_TN">{base_url}/thumb/{video["id"]}.jpg'
                 f'</upnp:albumArtURI>' if with_thumbnails else "")
    # <res> is the actual playable resource. protocolInfo tells the player how to fetch
    # it: "http-get : any network : MIME type : DLNA flags" (see DLNA_FEATURES).
    return (f'<item id="v:{video["id"]}@{xml_attr(parent_id)}" parentID="{xml_attr(parent_id)}" restricted="1">'
            f'<dc:title>{xml_text(video["title"])}</dc:title><upnp:class>object.item.videoItem</upnp:class>'
            f'{genres}{album_art}<res protocolInfo="http-get:*:{mime_type}:{DLNA_FEATURES}" '
            f'size="{video["size"]}">{xml_text(media_url)}</res></item>')


def render_didl(entries, base_url, with_thumbnails=False):
    """A complete DIDL-Lite document for a list of containers/items."""
    return DIDL_HEAD + "".join(render_object(entry, base_url, with_thumbnails) for entry in entries) + DIDL_TAIL


# --------------------------------------------------------------------------- SOAP

def soap_envelope(action, service_type, output_args):
    """The SOAP reply to a successful action: <u:{action}Response> holding each output argument.

    Values are XML-escaped, so a DIDL-Lite document ends up escaped inside <Result>.
    That's how UPnP does it: the player un-escapes it and parses it as its own document.
    """
    arguments_xml = "".join(f"<{name}>{xml_text(value)}</{name}>" for name, value in output_args.items())
    return ('<?xml version="1.0" encoding="utf-8"?>'
            '<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" '
            's:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/"><s:Body>'
            f'<u:{action}Response xmlns:u="{service_type}">{arguments_xml}</u:{action}Response>'
            '</s:Body></s:Envelope>')


def soap_fault(error_code, description):
    """A SOAP error reply. UPnP error codes: 401 invalid action, 402 invalid args, 701 no such object."""
    return ('<?xml version="1.0" encoding="utf-8"?>'
            '<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" '
            's:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/"><s:Body><s:Fault>'
            '<faultcode>s:Client</faultcode><faultstring>UPnPError</faultstring><detail>'
            '<UPnPError xmlns="urn:schemas-upnp-org:control-1-0">'
            f'<errorCode>{error_code}</errorCode><errorDescription>{xml_text(description)}</errorDescription>'
            '</UPnPError></detail></s:Fault></s:Body></s:Envelope>')


# --------------------------------------------------------------------------- service descriptions (SCPD)

def scpd(actions, state_variables):
    """A Service Control Protocol Description document.

    actions:         [(action name, [(argument name, "in"|"out", related state variable)])]
    state_variables: [(name, data type, sends events?)]

    In UPnP every argument is typed by pointing at a "state variable"; the
    A_ARG_TYPE_* variables exist only to give arguments a type.
    """
    actions_xml = ""
    for action_name, arguments in actions:
        actions_xml += f"<action><name>{action_name}</name><argumentList>"
        for argument_name, direction, state_variable in arguments:
            actions_xml += (f"<argument><name>{argument_name}</name><direction>{direction}</direction>"
                            f"<relatedStateVariable>{state_variable}</relatedStateVariable></argument>")
        actions_xml += "</argumentList></action>"
    variables_xml = "".join(
        f'<stateVariable sendEvents="{"yes" if sends_events else "no"}"><name>{name}</name>'
        f"<dataType>{data_type}</dataType></stateVariable>" for name, data_type, sends_events in state_variables)
    return ('<?xml version="1.0" encoding="utf-8"?><scpd xmlns="urn:schemas-upnp-org:service-1-0">'
            "<specVersion><major>1</major><minor>0</minor></specVersion>"
            f"<actionList>{actions_xml}</actionList><serviceStateTable>{variables_xml}</serviceStateTable></scpd>")


# Browse and Search return the same four values.
_BROWSE_OUTPUTS = [("Result", "out", "A_ARG_TYPE_Result"), ("NumberReturned", "out", "A_ARG_TYPE_Count"),
                   ("TotalMatches", "out", "A_ARG_TYPE_Count"), ("UpdateID", "out", "A_ARG_TYPE_UpdateID")]

# ContentDirectory: the service that lets players browse and search the library.
CDS_SCPD = scpd(
    [("GetSearchCapabilities", [("SearchCaps", "out", "SearchCapabilities")]),
     ("GetSortCapabilities", [("SortCaps", "out", "SortCapabilities")]),
     ("GetSystemUpdateID", [("Id", "out", "SystemUpdateID")]),
     ("Browse", [("ObjectID", "in", "A_ARG_TYPE_ObjectID"), ("BrowseFlag", "in", "A_ARG_TYPE_BrowseFlag"),
                 ("Filter", "in", "A_ARG_TYPE_Filter"), ("StartingIndex", "in", "A_ARG_TYPE_Index"),
                 ("RequestedCount", "in", "A_ARG_TYPE_Count"),
                 ("SortCriteria", "in", "A_ARG_TYPE_SortCriteria")] + _BROWSE_OUTPUTS),
     ("Search", [("ContainerID", "in", "A_ARG_TYPE_ObjectID"),
                 ("SearchCriteria", "in", "A_ARG_TYPE_SearchCriteria"), ("Filter", "in", "A_ARG_TYPE_Filter"),
                 ("StartingIndex", "in", "A_ARG_TYPE_Index"), ("RequestedCount", "in", "A_ARG_TYPE_Count"),
                 ("SortCriteria", "in", "A_ARG_TYPE_SortCriteria")] + _BROWSE_OUTPUTS)],
    [("SearchCapabilities", "string", False), ("SortCapabilities", "string", False),
     ("SystemUpdateID", "ui4", True), ("A_ARG_TYPE_ObjectID", "string", False),
     ("A_ARG_TYPE_Result", "string", False), ("A_ARG_TYPE_BrowseFlag", "string", False),
     ("A_ARG_TYPE_Filter", "string", False), ("A_ARG_TYPE_SortCriteria", "string", False),
     ("A_ARG_TYPE_SearchCriteria", "string", False), ("A_ARG_TYPE_Index", "ui4", False),
     ("A_ARG_TYPE_Count", "ui4", False), ("A_ARG_TYPE_UpdateID", "ui4", False)])

# ConnectionManager: required by the MediaServer spec. Mostly a formality for a
# server that just serves files over HTTP; it lists the formats we can send.
CMS_SCPD = scpd(
    [("GetProtocolInfo", [("Source", "out", "SourceProtocolInfo"), ("Sink", "out", "SinkProtocolInfo")]),
     ("GetCurrentConnectionIDs", [("ConnectionIDs", "out", "CurrentConnectionIDs")]),
     ("GetCurrentConnectionInfo", [
         ("ConnectionID", "in", "A_ARG_TYPE_ConnectionID"), ("RcsID", "out", "A_ARG_TYPE_RcsID"),
         ("AVTransportID", "out", "A_ARG_TYPE_AVTransportID"),
         ("ProtocolInfo", "out", "A_ARG_TYPE_ProtocolInfo"),
         ("PeerConnectionManager", "out", "A_ARG_TYPE_ConnectionManager"),
         ("PeerConnectionID", "out", "A_ARG_TYPE_ConnectionID"),
         ("Direction", "out", "A_ARG_TYPE_Direction"), ("Status", "out", "A_ARG_TYPE_ConnectionStatus")])],
    [("SourceProtocolInfo", "string", True), ("SinkProtocolInfo", "string", True),
     ("CurrentConnectionIDs", "string", True), ("A_ARG_TYPE_ConnectionStatus", "string", False),
     ("A_ARG_TYPE_ConnectionManager", "string", False), ("A_ARG_TYPE_Direction", "string", False),
     ("A_ARG_TYPE_ProtocolInfo", "string", False), ("A_ARG_TYPE_ConnectionID", "i4", False),
     ("A_ARG_TYPE_AVTransportID", "i4", False), ("A_ARG_TYPE_RcsID", "i4", False)])
