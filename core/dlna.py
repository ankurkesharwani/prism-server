"""The two UPnP services a MediaServer offers, as plain Python.

When a player calls an action (say ContentDirectory "Browse"), http_server.py
parses the SOAP request into an action name and a dict of arguments, calls
``MediaServer.handle_action`` and wraps the returned dict in a SOAP reply.
"""

from .constants import VIDEO_MIME
from .content_tree import ContentTree, Item
from .upnp import device_description, render_didl


class MediaServer:
    """The ContentDirectory and ConnectionManager services."""

    def __init__(self, library, friendly_name, thumbnailer=None):
        self.library = library
        self.tree = ContentTree(library)
        self.friendly_name = friendly_name
        self.with_thumbnails = bool(thumbnailer)
        self.uuid = library.device_uuid()

    def description(self):
        return device_description(self.friendly_name, self.uuid)

    def handle_action(self, service, action, args, base_url):
        """Run a SOAP action and return its output arguments, or None for an unknown action.

        service:  "cds" (ContentDirectory) or "cms" (ConnectionManager)
        args:     the action's input arguments, e.g. {"ObjectID": "0", "BrowseFlag": ...}
        base_url: how the player reached us, used to build media URLs

        May raise content_tree's NoSuchObject (UPnP error 701) or ValueError (402).
        """
        if service == "cds":
            return self._content_directory(action, args, base_url)
        return self._connection_manager(action)

    def _content_directory(self, action, args, base_url):
        library = self.library

        if action in ("Browse", "Search"):
            if action == "Browse":
                object_id = args.get("ObjectID") or "0"
                if args.get("BrowseFlag") == "BrowseMetadata":
                    entries = [self.tree.metadata(object_id)]  # the object itself
                else:
                    entries = self.tree.children(object_id)    # "BrowseDirectChildren": what's inside
            else:
                container_id = args.get("ContainerID") or "0"
                entries = [Item(video, container_id)
                           for video in library.upnp_search(args.get("SearchCriteria", ""))]

            # Players page through big folders: "give me RequestedCount entries starting
            # at StartingIndex". RequestedCount 0 means "everything".
            start = int(args.get("StartingIndex") or 0)
            count = int(args.get("RequestedCount") or 0)
            page = entries[start:start + count] if count > 0 else entries[start:]
            return {"Result": render_didl(page, base_url, self.with_thumbnails),
                    "NumberReturned": len(page),
                    "TotalMatches": len(entries),
                    "UpdateID": library.update_id()}

        if action == "GetSearchCapabilities":
            return {"SearchCaps": "dc:title,upnp:genre,upnp:class"}
        if action == "GetSortCapabilities":
            return {"SortCaps": "dc:title"}
        if action == "GetSystemUpdateID":
            return {"Id": library.update_id()}
        return None

    @staticmethod
    def _connection_manager(action):
        if action == "GetProtocolInfo":
            # Everything we can send: "http-get:*:<mime type>:*" for each format.
            mime_types = sorted(set(VIDEO_MIME.values()))
            return {"Source": ",".join(f"http-get:*:{mime}:*" for mime in mime_types), "Sink": ""}
        if action == "GetCurrentConnectionIDs":
            return {"ConnectionIDs": "0"}  # we don't track connections; "0" is the spec's default
        if action == "GetCurrentConnectionInfo":
            return {"RcsID": "-1", "AVTransportID": "-1", "ProtocolInfo": "", "PeerConnectionManager": "",
                    "PeerConnectionID": "-1", "Direction": "Output", "Status": "OK"}
        return None
