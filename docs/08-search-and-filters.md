# 8. Search and filters

**Code:** `core/search.py` (server), `frontend/src/filters.js` and `components/FilterPanel.jsx` (web UI)

TagDLNA has one small query language used in four places:

1. the web UI's **search box**,
2. the **filter panel**, which writes queries for you,
3. **saved searches**, which become player folders (`s:5`),
4. the player's **Latest web search** folder (`s:last`).

Because it's the same language everywhere, a view you build on the web page shows exactly the same videos when you open it as a folder in the headset.

## The syntax

| Term | Matches |
|---|---|
| `kyoto` | the word anywhere in the path or in a tag name |
| `"sunset beach"` | the exact phrase |
| `tag:vr180`, `tag:"sunset views"` | videos with exactly that tag |
| `rating:4` | exactly 4 stars |
| `rating:>=4`, `rating:4+` | 4 stars or more (also `>`, `<`, `<=`, `=`) |
| `rating:0` | unrated |
| `is:liked`, `is:disliked`, `is:rated`, `is:unrated` | by like state / rated or not |
| `folder:Travel`, `folder:"Travel/Japan"` | anywhere under that folder (not `Travel Extra/`) |
| `sort:added` / `rating` / `liked` / `size` / `title` | result order (newest, best, liked first, largest, A–Z) |
| `-anything` | excludes whatever the term matches: `-tag:watched`, `-is:disliked`, `-folder:Old` |

All terms must match (AND). Matching is case-insensitive.

## How it works

### Parsing

`parse_query()` uses one regular expression to split a query into **terms**:

```python
TERM_RE = re.compile(r'(-?)(?:(tag|rating|is|folder|sort):)?(?:"([^"]*)"|(\S+))', re.I)
```

Read it left to right: an optional `-`, an optional `kind:` prefix, then either a `"quoted value"` or a run of non-space characters. Each match becomes a tuple `(negated, kind, value)`:

```python
>>> parse_query('kyoto -tag:"sunset views" rating:>=4 sort:rating')
[(False, None, 'kyoto'),
 (True, 'tag', 'sunset views'),
 (False, 'rating', '>=4'),
 (False, 'sort', 'rating')]
```

### Matching

`matches(video, terms)` checks each term against the video dict and returns `False` as soon as one fails. The key line:

```python
if hit == negated:   # a wanted term missed, or an excluded term hit
    return False
```

`rating:` values are parsed by `RATING_RE` (`>=4`, `4+`, `<3` …) and compared with functions from Python's `operator` module. `is:` values look up a small function in `IS_CHECKS`. `sort:` terms are skipped here, since they don't filter.

### Sorting

`sort_videos(videos, terms)` applies the *last* `sort:` term. Videos arrive in title order from the database, and Python's sort is **stable** (equal items keep their order), so sorting by rating leaves videos with the same rating in A–Z order without extra work.

### Where it runs

```python
def search_with(self, conn, query):          # Library
    terms = parse_query(query)
    return sort_videos([v for v in self.query_videos(conn) if matches(v, terms)], terms)
```

It loads all videos and filters them in Python rather than translating the query into SQL. For a home library that's fast (milliseconds for thousands of videos) and keeps the language easy to extend: a new kind of term is a few lines in `matches()`. See [doc 11](11-extending.md#add-a-search-term).

## Filters are just search terms

The filter panel doesn't need its own API. `filters.js` turns the panel's state into terms and appends them to the search box text:

```js
// filters = { include: ['travel'], exclude: ['japan'], rating: '4', like: 'notdisliked',
//             folder: 'Travel Extra', sort: 'rating' }
buildQuery('beach', filters)
// → 'beach tag:travel -tag:japan rating:>=4 -is:disliked folder:"Travel Extra" sort:rating'
```

This is why **Save search** captures filters too: it saves `buildQuery(searchBoxText, filters)`. When you open a saved search, its full query goes into the search box and the filter panel is cleared, since the filters are already in the text.

Clicking a tag chip cycles it through *required → excluded → off* (`cycleTag()`), and clicking a tag anywhere else in the UI adds it as required (`includeTag()`).

## Next

[9. The web UI →](09-web-ui.md)
