# 4. Describing the device, and calling it with SOAP

**Code:** `core/upnp.py` (XML), `core/dlna.py` (actions), `Handler.handle_soap()` in `core/http_server.py`

Discovery gave the player one URL. This page covers what it finds there, and how it then calls the server's functions.

## Step 1: the device description

The player GETs the `LOCATION` URL, `/description.xml`. TagDLNA's (built by `upnp.device_description()`):

```xml
<root xmlns="urn:schemas-upnp-org:device-1-0" xmlns:dlna="urn:schemas-dlna-org:device-1-0">
  <specVersion><major>1</major><minor>0</minor></specVersion>
  <device>
    <deviceType>urn:schemas-upnp-org:device:MediaServer:1</deviceType>
    <friendlyName>TagDLNA</friendlyName>
    <manufacturer>TagDLNA</manufacturer>
    <modelName>TagDLNA</modelName>
    <modelDescription>Tag-based video server</modelDescription>
    <modelNumber>1.0</modelNumber>
    <UDN>uuid:4b9edd5c-0000-0000-0000-a3c5e702222f</UDN>
    <dlna:X_DLNADOC>DMS-1.50</dlna:X_DLNADOC>
    <presentationURL>/</presentationURL>
    <serviceList>
      <service>
        <serviceType>urn:schemas-upnp-org:service:ContentDirectory:1</serviceType>
        <serviceId>urn:upnp-org:serviceId:ContentDirectory</serviceId>
        <SCPDURL>/ContentDirectory.xml</SCPDURL>
        <controlURL>/ctl/ContentDirectory</controlURL>
        <eventSubURL>/evt/ContentDirectory</eventSubURL>
      </service>
      <service>
        <serviceType>urn:schemas-upnp-org:service:ConnectionManager:1</serviceType>
        …same shape…
      </service>
    </serviceList>
  </device>
</root>
```

| Element | Meaning |
|---|---|
| `deviceType` | What kind of device: a MediaServer, version 1 |
| `friendlyName` | The name players show in their list. Set with `--name` |
| `UDN` | *Unique Device Name*: `uuid:` + the permanent device UUID. Same value as in the SSDP `USN` |
| `dlna:X_DLNADOC` | "I follow DLNA guidelines, version 1.50, as a DMS (Digital Media Server)". Some players check for this |
| `presentationURL` | A web page for humans. Ours is the web UI, so some players show a "open in browser" link |
| `serviceList` | The services this device offers, with three URLs each (below) |

Each service has three URLs:

- **`SCPDURL`**: the service's description: which actions it has and their arguments.
- **`controlURL`**: where to POST action calls.
- **`eventSubURL`**: where to subscribe to change events.

### The two services of a MediaServer

A UPnP MediaServer must offer two services:

- **ContentDirectory** (CDS): browse and search the media. This is where all the interesting work happens. → [doc 5](05-content-directory.md)
- **ConnectionManager** (CMS): reports which formats the server can send, and tracks "connections". For a server that just serves HTTP files this is mostly a formality; `MediaServer._connection_manager()` answers its three actions with fixed values and the list of MIME types from `VIDEO_MIME`.

(A full MediaServer may also offer AVTransport, for servers that push playback. TagDLNA doesn't need it.)

## Step 2: the service descriptions (SCPD)

**SCPD** stands for *Service Control Protocol Description*: a machine-readable API spec. `/ContentDirectory.xml` lists actions like:

```xml
<action>
  <name>Browse</name>
  <argumentList>
    <argument><name>ObjectID</name><direction>in</direction>
              <relatedStateVariable>A_ARG_TYPE_ObjectID</relatedStateVariable></argument>
    <argument><name>BrowseFlag</name><direction>in</direction> …</argument>
    …
    <argument><name>Result</name><direction>out</direction> …</argument>
    <argument><name>NumberReturned</name><direction>out</direction> …</argument>
    <argument><name>TotalMatches</name><direction>out</direction> …</argument>
    <argument><name>UpdateID</name><direction>out</direction> …</argument>
  </argumentList>
</action>
```

and a `serviceStateTable` of *state variables*:

```xml
<stateVariable sendEvents="no"><name>A_ARG_TYPE_ObjectID</name><dataType>string</dataType></stateVariable>
<stateVariable sendEvents="yes"><name>SystemUpdateID</name><dataType>ui4</dataType></stateVariable>
```

The odd part: **UPnP arguments get their type by pointing at a state variable.** Variables named `A_ARG_TYPE_*` exist only to give an argument a type (`string`, `ui4` = unsigned 32-bit int, …). Real state variables like `SystemUpdateID` can also be *evented*: subscribers are told when they change.

In TagDLNA both SCPDs are built once at import time by `upnp.scpd(actions, state_variables)` from Python lists, as `CDS_SCPD` and `CMS_SCPD`. Most players never even fetch them; they already know the standard services.

## Step 3: calling an action with SOAP

**SOAP** is an XML format for remote procedure calls. To call an action, the player POSTs an XML *envelope* to the service's `controlURL`:

```http
POST /ctl/ContentDirectory HTTP/1.1
Content-Type: text/xml; charset="utf-8"
SOAPACTION: "urn:schemas-upnp-org:service:ContentDirectory:1#Browse"
```

```xml
<?xml version="1.0"?>
<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/"
            s:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/">
  <s:Body>
    <u:Browse xmlns:u="urn:schemas-upnp-org:service:ContentDirectory:1">
      <ObjectID>0</ObjectID>
      <BrowseFlag>BrowseDirectChildren</BrowseFlag>
      <Filter>*</Filter>
      <StartingIndex>0</StartingIndex>
      <RequestedCount>0</RequestedCount>
      <SortCriteria></SortCriteria>
    </u:Browse>
  </s:Body>
</s:Envelope>
```

The element inside `<s:Body>` names the action (`Browse`); its children are the input arguments.

The reply wraps the output arguments in `<u:BrowseResponse>`:

```xml
<s:Envelope …><s:Body>
  <u:BrowseResponse xmlns:u="urn:schemas-upnp-org:service:ContentDirectory:1">
    <Result>&lt;DIDL-Lite xmlns=…&gt;&lt;container id="tags" parentID="0" …</Result>
    <NumberReturned>8</NumberReturned>
    <TotalMatches>8</TotalMatches>
    <UpdateID>3</UpdateID>
  </u:BrowseResponse>
</s:Body></s:Envelope>
```

Notice `Result` contains **escaped XML** (`&lt;` instead of `<`). The DIDL-Lite document describing the folder is a *string value* inside the SOAP document. The player un-escapes it and parses it separately. That's simply how UPnP was designed, and `upnp.soap_envelope()` does it by escaping every output value with `xml_text()`.

### Errors

Failures are returned as a SOAP **Fault** with HTTP status **500**, containing a UPnP error code:

```xml
<s:Fault>
  <faultcode>s:Client</faultcode><faultstring>UPnPError</faultstring>
  <detail><UPnPError xmlns="urn:schemas-upnp-org:control-1-0">
    <errorCode>701</errorCode><errorDescription>No such object</errorDescription>
  </UPnPError></detail>
</s:Fault>
```

| Code | Meaning | TagDLNA raises it when |
|---|---|---|
| 401 | Invalid action | `handle_action()` returns `None` (unknown action name) |
| 402 | Invalid args | a `ValueError`, e.g. `StartingIndex` isn't a number |
| 701 | No such object | `NoSuchObject` from `ContentTree`, e.g. a tag that was deleted |

### How TagDLNA handles a SOAP call

`Handler.handle_soap(service)`:

1. Read the body and parse it with `xml.etree.ElementTree`.
2. Find the `Body` element. ElementTree writes tags as `{namespace}Body`, so the code compares the part after `}`; this works whatever namespace prefix the player used.
3. The first child of `Body` is the action; its children become an `args` dict.
4. Call `MediaServer.handle_action(service, action, args, base_url)`, which returns a dict of output arguments.
5. Wrap it with `soap_envelope()`, or `soap_fault()` on error.

`base_url` is built from the request's `Host` header, so the video URLs in the reply use the exact address the player used to reach us.

## Events (GENA), briefly

UPnP lets clients `SUBSCRIBE` to a service's `eventSubURL`; the device then sends `NOTIFY` HTTP requests to a callback URL when evented variables (like `SystemUpdateID`) change. TagDLNA accepts subscriptions and replies with a subscription ID (some players refuse to continue otherwise) but **never sends events**. Players see changes through the `UpdateID` that comes back with every Browse instead. → [doc 5](05-content-directory.md#updateid-telling-players-something-changed)

## Next

[5. The ContentDirectory →](05-content-directory.md)
