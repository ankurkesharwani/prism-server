"""JSON API used by the React web UI (frontend/).

    GET  /api/state            sidebar data: tags, rules, searches, folders, settings
    GET  /api/videos?q=&offset=&limit=   search results, one page at a time
    POST /api/tags             {"ids": [...], "add": [...]} or {"ids": [...], "remove": [...]}
    POST /api/rate             {"ids": [...], "rating": 0-5} and/or {"liked": -1|0|1}
    POST /api/rules            {"folder": "...", "tag": "...", "action": "add"|"remove"}
    POST /api/searches         {"name": "...", "query": "..."} or {"id": 3, "delete": true}
    POST /api/rescan           {}
    POST /api/delete           {"ids": [...]}       (only with --allow-delete)
    POST /api/trash/empty      {}                   (only with --allow-delete)

Bad input raises ApiError, which http_server.py turns into HTTP 400.
"""

from .util import ApiError, normalize_tag


def video_json(video):
    """A library video dict as sent to the browser."""
    return {"id": video["id"], "path": video["path"], "title": video["title"], "size": video["size"],
            "tags": [{"name": name, "auto": source == "auto"} for name, source in video["tags"]],
            "rating": video["rating"], "liked": video["liked"]}


class WebApi:
    def __init__(self, library, friendly_name, thumbnailer=None, allow_delete=False):
        self.library = library
        self.friendly_name = friendly_name
        self.thumbnailer = thumbnailer
        self.allow_delete = allow_delete

    def state(self):
        """GET /api/state"""
        state = {**self.library.overview(), "name": self.friendly_name, "thumbs": bool(self.thumbnailer),
                 "allowDelete": self.allow_delete}
        if self.allow_delete:
            state["trash"] = self.library.trash_info()
        return state

    def videos(self, query_params):
        """GET /api/videos -- query_params as parsed by urllib's parse_qs ({"q": ["..."], ...})."""
        query = query_params.get("q", [""])[0]
        offset = int(query_params.get("offset", ["0"])[0])
        limit = min(int(query_params.get("limit", ["200"])[0]), 5000)
        results = self.library.search(query)
        if query.strip() and offset == 0:  # a new search (not "show more"): offer it to players
            self.library.set_last_search(query.strip())
        return {"total": len(results),
                "ids": [video["id"] for video in results],  # all ids, for "select all results"
                "items": [video_json(video) for video in results[offset:offset + limit]]}

    def post(self, path, body):
        """POST /api/... -- body is the parsed JSON request body."""
        library = self.library

        if path == "/api/tags":
            video_ids = [int(video_id) for video_id in body.get("ids", [])]
            if body.get("add"):
                library.add_tags(video_ids, body["add"])
            if body.get("remove"):
                library.remove_tags(video_ids, body["remove"])
            return {"ok": True}

        if path == "/api/rate":
            video_ids = [int(video_id) for video_id in body.get("ids", [])]
            rating, liked = body.get("rating"), body.get("liked")
            if rating is not None and (type(rating) is not int or not 0 <= rating <= 5):
                raise ApiError("rating must be a whole number from 0 to 5")
            if liked is not None and liked not in (-1, 0, 1):
                raise ApiError("liked must be -1, 0 or 1")
            library.rate(video_ids, rating, liked)
            return {"ok": True}

        if path == "/api/rules":
            folder = str(body.get("folder", "")).strip("/")
            tag = normalize_tag(body.get("tag", ""))
            if not tag:
                raise ApiError("tag is required")
            library.set_folder_rule(folder, tag, add=body.get("action") != "remove")
            return {"ok": True}

        if path == "/api/searches":
            if body.get("delete"):
                library.delete_search(int(body["id"]))
            else:
                name, query = str(body.get("name", "")).strip(), str(body.get("query", "")).strip()
                if not name or not query:
                    raise ApiError("name and query are required")
                library.save_search(name, query)
            return {"ok": True}

        if path == "/api/rescan":
            return library.scan()

        if path == "/api/delete":
            self._require_delete_allowed()
            video_ids = [int(video_id) for video_id in body.get("ids", [])]
            trashed, failed = library.trash_videos(video_ids)
            if self.thumbnailer:
                for video_id in video_ids:
                    self.thumbnailer.forget(video_id)
            return {"deleted": len(trashed), "failed": failed}

        if path == "/api/trash/empty":
            self._require_delete_allowed()
            return library.empty_trash()

        raise ApiError("unknown endpoint")

    def _require_delete_allowed(self):
        if not self.allow_delete:
            raise ApiError("deleting is turned off; start the server with --allow-delete")
