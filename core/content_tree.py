"""The virtual folder tree that DLNA players browse.

A DLNA media server doesn't have to show players its real folders. It presents
a tree of *objects*: **containers** (folders) and **items** (videos), each with
an *object ID* chosen by the server. The player starts at ID "0" (the root) and
asks for the children of whatever the user opens. See docs/04-content-directory.md.

TagDLNA's tree, and the object IDs it uses::

    0                         root
    ├── tags                  By Tag
    │   └── t:3               one tag              ("t:" + tag id)
    │       ├── n:3           + Narrow down...     ("n:" + the tag ids so far)
    │       │   └── t:3,7     two tags combined    (videos with tag 3 AND tag 7)
    │       └── v:42@t:3      a video              ("v:" + video id + "@" + parent id)
    ├── searches              Saved Searches
    │   ├── s:last            the latest search typed on the web page
    │   └── s:5               a saved search       ("s:" + saved search id)
    ├── liked                 Liked
    ├── rated                 By Rating
    │   └── r:4               4+ stars             ("r:" + minimum stars)
    ├── folders               Folders
    │   └── d:VHJhdmVs        a real folder        ("d:" + base64 of its path)
    ├── recent                Recently Added
    ├── all                   All Videos
    └── untagged              Untagged

The same video appears in many places, so its item ID includes the parent
("v:42@t:3"). That way, when a player asks about an item, we know which folder
it was looking at.
"""

from typing import NamedTuple

from .constants import NARROW_TITLE, RECENT_LIMIT, ROOT_CONTAINERS, ROOT_TITLES
from .util import NoSuchObject, b64d, b64e


class Container(NamedTuple):
    """A folder in the player."""
    id: str
    parent_id: str
    title: str
    child_count: int


class Item(NamedTuple):
    """A playable video in the player (`video` is a library video dict)."""
    video: dict
    parent_id: str


class ContentTree:
    """Answers "what's inside object X?" and "what is object X?" for the ContentDirectory service."""

    def __init__(self, library):
        self.library = library

    # ------------------------------------------------------------------ public

    def children(self, object_id):
        """The containers and items inside container `object_id` (a Browse "BrowseDirectChildren")."""
        library = self.library
        with library.db() as conn:
            if object_id == "0":
                return self._root_children(conn)

            if object_id == "tags":
                return [Container(f"t:{tag_id}", object_id, f"{name} ({count})", count)
                        for tag_id, name, count in library.tag_counts(conn)]

            if object_id.startswith("t:"):  # videos having ALL of these tags
                tag_ids, _ = self._parse_tag_ids(conn, object_id[2:])
                subquery, params = self._videos_with_all_tags_sql(tag_ids)
                videos = library.query_videos(conn, f"v.id IN ({subquery})", params)
                entries = []
                # Offer "narrow down" only if another tag would actually split this list.
                if self._narrowing_tags(conn, tag_ids, len(videos)):
                    entries.append(Container("n:" + _join_ids(tag_ids), object_id, NARROW_TITLE, 1))
                return entries + [Item(video, object_id) for video in videos]

            if object_id.startswith("n:"):  # the tags you can add to narrow down further
                tag_ids, _ = self._parse_tag_ids(conn, object_id[2:])
                subquery, params = self._videos_with_all_tags_sql(tag_ids)
                total = conn.execute(f"SELECT COUNT(*) FROM ({subquery})", params).fetchone()[0]
                base = _join_ids(tag_ids)
                return [Container(f"t:{base},{tag_id}", object_id, f"{name} ({count})", count)
                        for tag_id, name, count in self._narrowing_tags(conn, tag_ids, total)]

            if object_id == "folders" or object_id.startswith("d:"):
                folder = "" if object_id == "folders" else self._decode_folder_id(object_id)
                subfolders, videos = self._folder_listing(conn, folder)
                if folder and not subfolders and not videos:
                    raise NoSuchObject(object_id)
                return ([Container("d:" + b64e(path), object_id, name, count) for name, path, count in subfolders]
                        + [Item(video, object_id) for video in videos])

            if object_id == "searches":
                entries = []
                last_search = library.get_meta(conn, "last_search")
                if last_search:
                    entries.append(Container("s:last", object_id, f"Latest web search: {last_search}", 1))
                for search_id, name in conn.execute(
                        "SELECT id, name FROM saved_searches ORDER BY name COLLATE NOCASE"):
                    entries.append(Container(f"s:{search_id}", object_id, name, 1))
                return entries

            if object_id.startswith("s:"):
                query = self._saved_search_query(conn, object_id)
                return [Item(video, object_id) for video in library.search_with(conn, query)]

            if object_id == "liked":
                return [Item(video, object_id) for video in library.query_videos(conn, "v.liked > 0")]

            if object_id == "rated":
                return [Container(f"r:{stars}", object_id, self._rating_title(stars, count), count)
                        for stars, count in self._rating_levels(conn)]

            if object_id.startswith("r:"):
                min_stars = self._parse_rating_level(object_id)
                return [Item(video, object_id) for video in library.query_videos(
                    conn, "v.rating >= ?", (min_stars,), order="v.rating DESC, v.title COLLATE NOCASE")]

            if object_id == "recent":
                return [Item(video, object_id) for video in library.query_videos(
                    conn, order="v.added DESC, v.title COLLATE NOCASE", limit=RECENT_LIMIT)]

            if object_id == "all":
                return [Item(video, object_id) for video in library.query_videos(conn)]

            if object_id == "untagged":
                return [Item(video, object_id) for video in library.query_videos(
                    conn, "NOT EXISTS (SELECT 1 FROM video_tags WHERE video_id=v.id)")]

        raise NoSuchObject(object_id)

    def describe(self, object_id):
        """(title, parent ID) of a container, for a Browse "BrowseMetadata" request."""
        with self.library.db() as conn:
            if object_id == "0":
                return "TagDLNA", "-1"  # "-1" means "no parent" in UPnP
            if object_id in ROOT_TITLES:
                return ROOT_TITLES[object_id], "0"
            if object_id.startswith("t:"):
                tag_ids, tag_names = self._parse_tag_ids(conn, object_id[2:])
                # "t:3,7" was reached through "n:3" (narrowing "t:3"); a single tag lives under "tags".
                parent = "tags" if len(tag_ids) == 1 else "n:" + _join_ids(tag_ids[:-1])
                return " + ".join(tag_names), parent
            if object_id.startswith("n:"):
                tag_ids, _ = self._parse_tag_ids(conn, object_id[2:])
                return NARROW_TITLE, "t:" + _join_ids(tag_ids)
            if object_id.startswith("d:"):
                folder = self._decode_folder_id(object_id)
                parent_folder = folder.rsplit("/", 1)[0] if "/" in folder else ""
                parent_id = ("d:" + b64e(parent_folder)) if parent_folder else "folders"
                return folder.rsplit("/", 1)[-1], parent_id
            if object_id.startswith("r:"):
                min_stars = self._parse_rating_level(object_id)
                count = conn.execute("SELECT COUNT(*) FROM videos WHERE rating>=?", (min_stars,)).fetchone()[0]
                return self._rating_title(min_stars, count), "rated"
            if object_id == "s:last":
                return f"Latest web search: {self.library.get_meta(conn, 'last_search', '')}", "searches"
            if object_id.startswith("s:"):
                try:
                    row = conn.execute("SELECT name FROM saved_searches WHERE id=?",
                                       (int(object_id[2:]),)).fetchone()
                except ValueError:
                    row = None
                if row:
                    return row[0], "searches"
        raise NoSuchObject(object_id)

    def metadata(self, object_id):
        """The object itself (container or item), for a Browse "BrowseMetadata" request."""
        if object_id.startswith("v:"):
            video_id, _, parent_id = object_id[2:].partition("@")
            try:
                video = self.library.get_video(int(video_id))
            except ValueError:
                video = None
            if not video:
                raise NoSuchObject(object_id)
            return Item(video, parent_id or "all")
        title, parent_id = self.describe(object_id)
        return Container(object_id, parent_id, title, len(self.children(object_id)))

    # ------------------------------------------------------------------ helpers

    def _root_children(self, conn):
        library = self.library
        video_count = conn.execute("SELECT COUNT(*) FROM videos").fetchone()[0]
        child_counts = {
            "tags": conn.execute("SELECT COUNT(DISTINCT tag_id) FROM video_tags").fetchone()[0],
            "searches": conn.execute("SELECT COUNT(*) FROM saved_searches").fetchone()[0]
            + (1 if library.get_meta(conn, "last_search") else 0),
            "liked": conn.execute("SELECT COUNT(*) FROM videos WHERE liked>0").fetchone()[0],
            "rated": len(self._rating_levels(conn)),
            "folders": video_count,
            "recent": min(video_count, RECENT_LIMIT),
            "all": video_count,
            "untagged": conn.execute("SELECT COUNT(*) FROM videos v WHERE NOT EXISTS "
                                     "(SELECT 1 FROM video_tags WHERE video_id=v.id)").fetchone()[0],
        }
        return [Container(key, "0", title, child_counts[key]) for key, title in ROOT_CONTAINERS]

    @staticmethod
    def _parse_tag_ids(conn, comma_separated):
        """"3,7" -> ([3, 7], ["travel", "japan"]). Unknown or malformed ids -> NoSuchObject."""
        try:
            tag_ids = list(dict.fromkeys(int(part) for part in comma_separated.split(",")))  # dedupe, keep order
        except ValueError:
            raise NoSuchObject(comma_separated)
        tag_names = []
        for tag_id in tag_ids:
            row = conn.execute("SELECT name FROM tags WHERE id=?", (tag_id,)).fetchone()
            if not row:
                raise NoSuchObject(comma_separated)
            tag_names.append(row[0])
        return tag_ids, tag_names

    @staticmethod
    def _videos_with_all_tags_sql(tag_ids):
        """SQL (and parameters) selecting ids of videos that have every one of `tag_ids`.

        Trick: take the links to any of the tags, group by video, and keep videos
        with as many links as there are tags.
        """
        placeholders = ",".join("?" * len(tag_ids))
        return (f"SELECT video_id FROM video_tags WHERE tag_id IN ({placeholders}) "
                f"GROUP BY video_id HAVING COUNT(*)=?",
                [*tag_ids, len(tag_ids)])

    def _narrowing_tags(self, conn, tag_ids, total_videos):
        """Other tags found on the videos that have all of `tag_ids`, with counts.

        Tags that every one of those videos has are left out: picking them
        wouldn't narrow anything down.
        """
        subquery, params = self._videos_with_all_tags_sql(tag_ids)
        placeholders = ",".join("?" * len(tag_ids))
        return conn.execute(
            f"SELECT t.id, t.name, COUNT(*) AS n FROM video_tags vt JOIN tags t ON t.id=vt.tag_id "
            f"WHERE vt.video_id IN ({subquery}) AND vt.tag_id NOT IN ({placeholders}) "
            f"GROUP BY t.id HAVING n < ? ORDER BY t.name", [*params, *tag_ids, total_videos]).fetchall()

    def _folder_listing(self, conn, folder):
        """Contents of a real folder: ([(subfolder name, subfolder path, video count)], [videos directly in it])."""
        prefix = folder + "/" if folder else ""
        videos_per_subfolder, videos_here = {}, []
        for video in self.library.query_videos(conn):
            path = video["path"]
            if not path.startswith(prefix):
                continue
            rest = path[len(prefix):]
            if "/" in rest:  # deeper down: count it towards the first subfolder
                subfolder = rest.split("/", 1)[0]
                videos_per_subfolder[subfolder] = videos_per_subfolder.get(subfolder, 0) + 1
            else:
                videos_here.append(video)
        subfolders = [(name, prefix + name, count)
                      for name, count in sorted(videos_per_subfolder.items(), key=lambda pair: pair[0].lower())]
        return subfolders, videos_here

    @staticmethod
    def _decode_folder_id(object_id):
        """"d:VHJhdmVs" -> "Travel". Paths are base64-encoded so any character is safe in an ID."""
        try:
            return b64d(object_id[2:])
        except Exception:
            raise NoSuchObject(object_id)

    def _saved_search_query(self, conn, object_id):
        if object_id == "s:last":
            return self.library.get_meta(conn, "last_search", "")
        try:
            row = conn.execute("SELECT query FROM saved_searches WHERE id=?", (int(object_id[2:]),)).fetchone()
        except ValueError:
            row = None
        if not row:
            raise NoSuchObject(object_id)
        return row[0]

    @staticmethod
    def _parse_rating_level(object_id):
        """The N of an "r:N" (N stars and up) container."""
        try:
            min_stars = int(object_id[2:])
        except ValueError:
            min_stars = 0
        if not 1 <= min_stars <= 5:
            raise NoSuchObject(object_id)
        return min_stars

    @staticmethod
    def _rating_title(min_stars, count):
        return f"{min_stars} stars ({count})" if min_stars == 5 else f"{min_stars}+ stars ({count})"

    @staticmethod
    def _rating_levels(conn):
        """[(N, number of videos with at least N stars)], 5 first.

        Levels that are empty, or hold the same videos as the level above, are left out.
        """
        levels, count_above = [], 0
        for min_stars in range(5, 0, -1):
            count = conn.execute("SELECT COUNT(*) FROM videos WHERE rating>=?", (min_stars,)).fetchone()[0]
            if count and count != count_above:
                levels.append((min_stars, count))
            count_above = count
        return levels


def _join_ids(ids):
    return ",".join(map(str, ids))
