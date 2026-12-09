# 5. The ContentDirectory: what players browse

**Code:** `core/dlna.py` (`MediaServer._content_directory`), `core/content_tree.py`, `upnp.render_didl()`

This is the heart of a media server. Everything you see in the player's folder view comes from the **Browse** action described here.

## Objects, containers and items

The ContentDirectory presents media as a **tree of objects**. Each object is either:

- a **container**: a folder. It has children.
- an **item**: something playable (a video, song or photo). It has one or more *resources*: URLs to the actual file.

Every object has:

- an **ID** (any string the server likes),
- a **parent ID** (the root's parent is `"-1"`),
- a **title**,
- a **class**, such as `object.container.storageFolder` or `object.item.videoItem`.

The root always has ID **`"0"`**. That's the one fixed point; every other ID is invented by the server and is opaque to the player. The player never builds an ID itself: it only uses IDs the server handed it in an earlier reply.

That's the freedom TagDLNA uses: the tree doesn't have to match folders on disk. **The same video can appear in many containers** (under each of its tags, under Liked, in a saved search, in its real folder).

In the code, `content_tree.py` represents these as two small named tuples:

```python
class Container(NamedTuple):   # a folder
    id: str
    parent_id: str
    title: str
    child_count: int

class Item(NamedTuple):        # a video
    video: dict                # a Library video dict
    parent_id: str
```

## TagDLNA's tree and its object IDs

The ID scheme (from the docstring at the top of `content_tree.py`):

```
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
```

Why each ID looks the way it does:

- **Prefixes** (`t:`, `s:`, `d:` …) let `children()` see at a glance what kind of container is being asked for.
- **`t:3,7`** encodes the whole tag combination in the ID. The server stores no per-player browsing state: any ID can be answered on its own, even after a restart.
- **`d:` + base64** because folder paths can contain any character, including the `:` and `,` used elsewhere in IDs. `util.b64e("Travel")` = `"VHJhdmVs"`.
- **`v:42@t:3`** because a video appears in many containers. A player sometimes asks for an item's metadata, and the reply must include the *right* parent. Putting the parent in the ID means we always know which one.

## The Browse action

```
Browse(ObjectID, BrowseFlag, Filter, StartingIndex, RequestedCount, SortCriteria)
  → Result, NumberReturned, TotalMatches, UpdateID
```

| Argument | TagDLNA's handling |
|---|---|
| `ObjectID` | Which object. Empty means `"0"` |
| `BrowseFlag` | `BrowseDirectChildren` → `tree.children(id)`: what's inside. `BrowseMetadata` → `tree.metadata(id)`: the object itself |
| `Filter` | Which properties the player wants (`*` = all). Ignored; we always send everything |
| `StartingIndex`, `RequestedCount` | Paging, below |
| `SortCriteria` | Ignored; each container has its own natural order |

| Output | Meaning |
|---|---|
| `Result` | A DIDL-Lite document with the containers/items on this page |
| `NumberReturned` | How many objects are in `Result` |
| `TotalMatches` | How many objects there are in total |
| `UpdateID` | The library's change counter |

### Paging

A folder can hold thousands of videos, so players fetch them a page at a time: "give me `RequestedCount` objects starting at `StartingIndex`". `RequestedCount = 0` means "all of them". `MediaServer._content_directory()`:

```python
start = int(args.get("StartingIndex") or 0)
count = int(args.get("RequestedCount") or 0)
page = entries[start:start + count] if count > 0 else entries[start:]
```

TagDLNA computes the full list and slices it. For a home library (thousands, not millions, of videos) that's fast and simple.

### `BrowseMetadata`

Asks about the object *itself*, not its children. Players use it to show a folder's title or to refresh one item. `ContentTree.metadata()` handles `v:` IDs by looking up the video; for containers it calls `describe()`, which returns `(title, parent_id)` for every ID type. Notice how `describe("t:3,7")` returns parent `"n:3"`: the tree has to be consistent in both directions.

## DIDL-Lite: the folder listing format

**DIDL-Lite** (*Digital Item Declaration Language*, lite version) is the XML format of `Result`. A real reply for a tag container, browsed with `RequestedCount=2`:

```xml
<DIDL-Lite xmlns="urn:schemas-upnp-org:metadata-1-0/DIDL-Lite/"
           xmlns:dc="http://purl.org/dc/elements/1.1/"
           xmlns:upnp="urn:schemas-upnp-org:metadata-1-0/upnp/"
           xmlns:dlna="urn:schemas-dlna-org:metadata-1-0/">
  <container id="n:9" parentID="t:9" restricted="1" searchable="1" childCount="1">
    <dc:title>+ Narrow down by another tag</dc:title>
    <upnp:class>object.container.storageFolder</upnp:class>
  </container>
  <item id="v:2@t:9" parentID="t:9" restricted="1">
    <dc:title>beach</dc:title>
    <upnp:class>object.item.videoItem</upnp:class>
    <upnp:genre>favourite</upnp:genre>
    <upnp:genre>travel</upnp:genre>
    <res protocolInfo="http-get:*:video/x-matroska:DLNA.ORG_OP=01;DLNA.ORG_CI=0;DLNA.ORG_FLAGS=01700000000000000000000000000000"
         size="3000">http://192.168.1.20:8200/media/2/beach.mkv</res>
  </item>
</DIDL-Lite>
<!-- NumberReturned=2, TotalMatches=3: there's one more item on the next page -->
```

Reading it:

- **Namespaces.** `dc:` is Dublin Core, a general metadata standard (`dc:title`, `dc:date`, `dc:creator`). `upnp:` holds UPnP-specific properties (`upnp:class`, `upnp:genre`, `upnp:albumArtURI`). `dlna:` holds DLNA additions.
- **`restricted="1"`**: the player may not modify this object.
- **`childCount`**: lets the player show "(12)" next to a folder without opening it.
- **`upnp:genre`**: TagDLNA exposes your tags as genres. Some players display or filter by genre.
- **`<res>`**: the *resource*, the URL to play. Its `protocolInfo` attribute is the single most important string in DLNA. → [doc 6](06-streaming.md#protocolinfo)
- **`upnp:albumArtURI`** (not shown; only when thumbnails are on): a thumbnail URL. `dlna:profileID="JPEG_TN"` says it's a small JPEG thumbnail.

`upnp.render_object()` builds one `<container>` or `<item>`; `render_didl()` wraps a list of them.

## How each container is computed

`ContentTree.children(object_id)` is one long `if` chain, one branch per ID type. The interesting ones:

### `tags` and `t:…`: browsing by tag

`tags` lists every tag with its video count (`Library.tag_counts()`).

`t:3,7` lists videos that have **all** the tags. The SQL trick in `_videos_with_all_tags_sql()`:

```sql
SELECT video_id FROM video_tags
WHERE tag_id IN (3, 7)
GROUP BY video_id
HAVING COUNT(*) = 2      -- has as many of these tags as we asked for → has all of them
```

### `n:…`: "Narrow down by another tag"

This is what makes tag browsing work without a keyboard. Inside `t:3` you get a `+ Narrow down` folder (`n:3`) listing the *other* tags found on those videos. Picking one opens `t:3,7`, which again offers `n:3,7`, and so on.

`_narrowing_tags()` finds those other tags and **leaves out tags that every video in the list has**: picking one would show the same list again. If no tag would narrow anything, the `+ Narrow down` folder isn't shown at all.

### `folders` and `d:…`: the real folder tree

`_folder_listing(folder)` walks every video path once: paths directly in the folder become items; deeper paths count towards their first subfolder. Folders aren't stored anywhere; they're derived from video paths, so an empty folder on disk never shows up.

### `searches` and `s:…`: saved searches

`s:5` runs the saved query through `Library.search_with()`, the same function the web UI's search uses. So **a filtered view on the web page becomes a folder in the player**: same query, same results, same sort order. `s:last` does the same with the latest search typed on the web page. That's how you "search from the headset": type on the web page in the Quest browser, then open *Latest web search* in the player.

### `liked`, `rated`, `r:N`

Simple SQL conditions (`v.liked > 0`, `v.rating >= N`). `_rating_levels()` hides rating folders that would show exactly the same videos as the level above (if nothing is rated 2, "2+ stars" equals "3+ stars").

## The Search action

The ContentDirectory also has a **Search** action that takes criteria like:

```
dc:title contains "kyoto" and upnp:class derivedfrom "object.item.videoItem"
```

Implementing that whole language would be a lot of work for little gain, since few players use it. `Library.upnp_search()` takes a shortcut: it pulls out every quoted value except class names (`object.…`) and searches for them as phrases. For what players actually send, that gives sensible results.

## UpdateID: telling players something changed

Players may cache folder listings. The **`SystemUpdateID`** is a counter the server increases whenever its content changes; it comes back as `UpdateID` with every Browse and from the `GetSystemUpdateID` action. A player that sees a new value knows its cache is stale.

In TagDLNA it's the `update_id` row in the `meta` table, increased by `Library._bump_update_id()` after scans that found changes, and after every tag, rating, rule or search change.

Strictly, UPnP also has *per-container* update IDs and evented notifications. TagDLNA keeps just the global counter. If a player still shows an old listing, backing out of the server and in again usually refreshes it.

## Next

[6. Streaming video →](06-streaming.md)
