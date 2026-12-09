"""Search query parsing, matching and sorting.

The same query language is used by the web UI's search box, the filter panel
(which writes these terms for you), saved searches and the player's
"Latest web search" folder.

Syntax (all terms must match):
  kyoto temple        words, found in the path or a tag
  "exact phrase"      quoted phrase
  tag:vr180           exact tag (tag:"two words" for spaces)
  rating:4            exactly 4 stars; also rating:>=4, rating:4+, rating:<3, rating:0 (unrated)
  is:liked            also is:disliked, is:rated, is:unrated
  folder:Travel       videos in a folder and its subfolders (folder:"two words" for spaces)
  sort:rating         order: title (default), added (newest first), rating (best first),
                      size (largest first), liked (liked first, disliked last)
  -word, -tag:x ...   put - in front of any term to exclude it

A query is parsed into *terms*: (negated, kind, value) tuples, e.g.
'-tag:"sunset views"' -> (True, "tag", "sunset views").
"""

import operator
import re

from .util import normalize_tag

# One term: optional "-", optional "kind:", then a "quoted value" or a bare word.
TERM_RE = re.compile(r'(-?)(?:(tag|rating|is|folder|sort):)?(?:"([^"]*)"|(\S+))', re.I)

# rating values: "4", "=4", ">=4", "<3", "4+" ...
RATING_RE = re.compile(r"^(>=|<=|>|<|=)?([0-5])(\+)?$")
RATING_COMPARISONS = {">=": operator.ge, "<=": operator.le, ">": operator.gt, "<": operator.lt, "=": operator.eq}

# is:<value> checks
IS_CHECKS = {
    "liked": lambda video: video["liked"] > 0,
    "disliked": lambda video: video["liked"] < 0,
    "rated": lambda video: video["rating"] > 0,
    "unrated": lambda video: video["rating"] == 0,
}

# sort:<value> keys. Videos arrive in title order and Python's sort is stable,
# so videos that tie stay alphabetical. "title" needs no sorting at all.
SORT_KEYS = {
    "title": None,
    "added": lambda video: -video["added"],
    "rating": lambda video: -video["rating"],
    "size": lambda video: -video["size"],
    "liked": lambda video: -video["liked"],
}


def parse_query(query):
    """Split a query into a list of (negated, kind, value) terms.

    kind is None (plain word or phrase), "tag", "rating", "is", "folder" or "sort".
    Values are lower-cased; matching is case-insensitive.
    """
    terms = []
    for minus, kind, quoted_value, bare_value in TERM_RE.findall(query or ""):
        value = (quoted_value or bare_value).strip().lower()
        if value:
            terms.append((bool(minus), kind.lower() or None, value))
    return terms


def _rating_matches(rating, condition):
    match = RATING_RE.match(condition)
    if not match:
        return False  # malformed, e.g. rating:9
    comparison, stars, plus = match.groups()
    compare = RATING_COMPARISONS[">=" if plus else (comparison or "=")]
    return compare(rating, int(stars))


def matches(video, terms):
    """True if the video satisfies every term."""
    path = video["path"].lower()
    tag_names = [name for name, _ in video["tags"]]
    for negated, kind, value in terms:
        if kind == "tag":
            hit = normalize_tag(value) in tag_names
        elif kind == "rating":
            hit = _rating_matches(video["rating"], value)
        elif kind == "folder":
            hit = path.startswith(value.strip("/") + "/")
        elif kind == "sort":
            continue  # ordering, not a filter
        elif kind == "is":
            check = IS_CHECKS.get(value)
            hit = bool(check and check(video))
        else:  # a plain word or phrase: anywhere in the path or in a tag
            hit = value in path or any(value in name for name in tag_names)
        if hit == negated:  # a wanted term missed, or an excluded term hit
            return False
    return True


def sort_videos(videos, terms):
    """Order a title-ordered list by the query's last sort: term, if any."""
    sort_values = [value for _, kind, value in terms if kind == "sort"]
    key = SORT_KEYS.get(sort_values[-1]) if sort_values else None
    return sorted(videos, key=key) if key else videos
