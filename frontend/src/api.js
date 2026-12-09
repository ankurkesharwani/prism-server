/**
 * Client for the Python server's JSON API (see core/api.py for the server side).
 *
 * Every function returns a Promise of the parsed JSON reply, and rejects with
 * an Error carrying the server's message if the request fails (HTTP 400/500).
 */

/** GET `path`, or POST `body` as JSON if a body is given. */
async function request(path, body) {
  const options = body === undefined
    ? {}
    : { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }
  const response = await fetch(path, options)
  if (!response.ok) throw new Error(await response.text())
  return response.json()
}

export const api = {
  /** Tags, folders, rules, saved searches and settings for the sidebar. */
  state: () => request('/api/state'),
  /** One page of search results: { total, ids (all matches), items (this page) }. */
  videos: (query, offset, limit) =>
    request(`/api/videos?q=${encodeURIComponent(query)}&offset=${offset}&limit=${limit}`),
  addTags: (videoIds, tags) => request('/api/tags', { ids: videoIds, add: tags }),
  removeTags: (videoIds, tags) => request('/api/tags', { ids: videoIds, remove: tags }),
  /** change is { rating: 0-5 } and/or { liked: -1 | 0 | 1 } */
  rate: (videoIds, change) => request('/api/rate', { ids: videoIds, ...change }),
  addRule: (folder, tag) => request('/api/rules', { action: 'add', folder, tag }),
  removeRule: (folder, tag) => request('/api/rules', { action: 'remove', folder, tag }),
  saveSearch: (name, query) => request('/api/searches', { name, query }),
  deleteSearch: (searchId) => request('/api/searches', { id: searchId, delete: true }),
  /** Rescan the media folder; resolves to { videos, added, moved, changed, removed, seconds }. */
  rescan: () => request('/api/rescan', {}),
  /** Move videos to the trash; resolves to { deleted, failed: [paths] }. Needs --allow-delete. */
  deleteVideos: (videoIds) => request('/api/delete', { ids: videoIds }),
  emptyTrash: () => request('/api/trash/empty', {}),
}

/** The URL that streams a video (the same one DLNA players get). */
export const mediaUrl = (video) => `/media/${video.id}/${encodeURIComponent(fileName(video.path))}`
export const thumbUrl = (video) => `/thumb/${video.id}.jpg`

/** "Travel/Japan/kyoto.mp4" -> "kyoto.mp4" */
export function fileName(path) {
  return path.split('/').pop()
}
