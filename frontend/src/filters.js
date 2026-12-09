// The filter panel is a friendlier way to write search terms. Filters are turned
// into the same syntax you can type (see core/search.py) and appended to the
// search box text, so "Save search" and the player's "Latest web search" keep
// working with filters too.

export const EMPTY_FILTERS = {
  include: [],     // tags a video must have
  exclude: [],     // tags a video must not have
  rating: '',      // '' any, '0' unrated, '1'..'5' at least that many stars
  like: '',        // '' any, 'liked', 'disliked', 'notdisliked'
  folder: '',      // '' everywhere, else a folder path (includes subfolders)
  sort: 'title',   // title | added | rating | size | liked
}

export const SORT_OPTIONS = [
  ['title', 'Title (A–Z)'],
  ['added', 'Recently added'],
  ['rating', 'Highest rated'],
  ['liked', 'Liked first'],
  ['size', 'Largest first'],
]

export const RATING_OPTIONS = [
  ['', 'Any rating'],
  ['5', '★★★★★ only'],
  ['4', '★★★★ & up'],
  ['3', '★★★ & up'],
  ['2', '★★ & up'],
  ['1', 'Rated (★ & up)'],
  ['0', 'Unrated'],
]

export const LIKE_OPTIONS = [
  ['', 'Liked or not'],
  ['liked', '👍 Liked'],
  ['notdisliked', 'Hide 👎 disliked'],
  ['disliked', '👎 Disliked'],
]

const quote = (v) => (/[\s"]/.test(v) ? `"${v.replace(/"/g, '')}"` : v)

export function filterTerms(f) {
  const terms = []
  f.include.forEach((t) => terms.push(`tag:${quote(t)}`))
  f.exclude.forEach((t) => terms.push(`-tag:${quote(t)}`))
  if (f.rating === '0') terms.push('rating:0')
  else if (f.rating) terms.push(`rating:>=${f.rating}`)
  if (f.like === 'liked') terms.push('is:liked')
  else if (f.like === 'disliked') terms.push('is:disliked')
  else if (f.like === 'notdisliked') terms.push('-is:disliked')
  if (f.folder) terms.push(`folder:${quote(f.folder)}`)
  if (f.sort && f.sort !== 'title') terms.push(`sort:${f.sort}`)
  return terms
}

/** The query sent to the server: search box text plus the filters. */
export function buildQuery(text, f) {
  return [text.trim(), ...filterTerms(f)].filter(Boolean).join(' ')
}

/** How many filters are active (sorting doesn't count). */
export function countFilters(f) {
  return f.include.length + f.exclude.length + (f.rating ? 1 : 0) + (f.like ? 1 : 0) + (f.folder ? 1 : 0)
}

/** Cycle a tag: neutral -> include -> exclude -> neutral. */
export function cycleTag(f, tag) {
  if (f.include.includes(tag)) {
    return { ...f, include: f.include.filter((t) => t !== tag), exclude: [...f.exclude, tag] }
  }
  if (f.exclude.includes(tag)) {
    return { ...f, exclude: f.exclude.filter((t) => t !== tag) }
  }
  return { ...f, include: [...f.include, tag] }
}

/** Require a tag (used when clicking a tag on a video). */
export function includeTag(f, tag) {
  if (f.include.includes(tag)) return f
  return { ...f, include: [...f.include, tag], exclude: f.exclude.filter((t) => t !== tag) }
}
