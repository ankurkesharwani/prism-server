/**
 * The whole web UI. App owns all the state and every action that talks to the
 * server; the components in ./components only display things and report clicks
 * back through `on...` callbacks.
 *
 * Data flow:
 *   - `overview` (GET /api/state): tags, folders, folder rules, saved searches, settings.
 *     Feeds the sidebar, filter panel and tag suggestions.
 *   - `results` (GET /api/videos): the videos matching the search box + filters.
 *   - After a change (tagging, deleting, ...) we usually call refresh(), which reloads
 *     both. Ratings are the exception: they patch the one video in place so
 *     clicking stars stays instant.
 */
import { useCallback, useEffect, useRef, useState } from 'react'
import { api } from './api.js'
import { formatSize, plural, storage } from './utils.js'
import { EMPTY_FILTERS, buildQuery, countFilters, includeTag } from './filters.js'
import { useToast } from './hooks/useToast.js'
import Header from './components/Header.jsx'
import FilterPanel, { ActiveFilters } from './components/FilterPanel.jsx'
import Sidebar from './components/Sidebar.jsx'
import BulkBar from './components/BulkBar.jsx'
import VideoList from './components/VideoList.jsx'
import Player from './components/Player.jsx'
import Toast from './components/Toast.jsx'

const PAGE_SIZE = 200          // videos fetched per "Show more"
const SEARCH_DEBOUNCE_MS = 300 // wait this long after the last keystroke before searching
const EMPTY_OVERVIEW = { name: 'TagDLNA', tags: [], rules: [], searches: [], folders: [], videos: 0, thumbs: false }

export default function App() {
  const [overview, setOverview] = useState(EMPTY_OVERVIEW)
  const [query, setQuery] = useState('')                 // the search box text
  const [filters, setFilters] = useState(EMPTY_FILTERS)  // the filter panel's choices
  const [filtersOpen, setFiltersOpen] = useState(() => storage.get('filters-open') === '1')
  const [results, setResults] = useState({ items: [], total: 0, ids: [] })
  const [selectedIds, setSelectedIds] = useState(() => new Set())
  const [playingId, setPlayingId] = useState(null)       // video open in the player, or null
  const [gridView, setGridView] = useState(() => storage.get('view') === 'grid')
  const [scanning, setScanning] = useState(false)
  const [toastMessage, showToast] = useToast()

  // Refs mirror state that async callbacks need to read. A callback created by
  // useCallback would otherwise see the values from when it was created.
  const queryRef = useRef('')
  const filtersRef = useRef(EMPTY_FILTERS)
  const itemsRef = useRef([])
  const latestSearchNumber = useRef(0)
  const searchTimer = useRef(null)
  const lastPlayingVideo = useRef(null)
  const playingIdRef = useRef(null)
  playingIdRef.current = playingId

  // Wraps an async action so errors show as a toast instead of being lost.
  // The wrapped function resolves to false if the action threw or returned
  // false (e.g. the user cancelled), true otherwise. Inputs use this to know
  // whether to clear themselves.
  const guard = useCallback((action) => async (...args) => {
    try { return (await action(...args)) !== false } catch (error) { showToast(error.message); return false }
  }, [showToast])

  // ------------------------------------------------------------------ loading data

  const loadOverview = useCallback(async () => {
    const data = await api.state()
    setOverview(data)
    document.title = data.name
  }, [])

  /**
   * Fetch search results. append=false starts over (but keeps as many results
   * as are already shown, so a refresh doesn't collapse a long list);
   * append=true fetches the next page for "Show more".
   */
  const search = useCallback(async (append = false) => {
    // Responses can arrive out of order when typing fast; only the newest search may update the list.
    const searchNumber = ++latestSearchNumber.current
    const shown = itemsRef.current
    const offset = append ? shown.length : 0
    const limit = append ? PAGE_SIZE : Math.max(PAGE_SIZE, shown.length)
    const response = await api.videos(buildQuery(queryRef.current, filtersRef.current), offset, limit)
    if (searchNumber !== latestSearchNumber.current) return
    const items = append ? shown.concat(response.items) : response.items
    itemsRef.current = items
    setResults({ items, total: response.total, ids: response.ids })
  }, [])

  const refresh = useCallback(async () => {
    await loadOverview()
    await search(false)
  }, [loadOverview, search])

  useEffect(() => { refresh().catch((error) => showToast(error.message)) }, [refresh, showToast])
  useEffect(() => () => clearTimeout(searchTimer.current), [])

  // ------------------------------------------------------------------ search box and filters

  const searchNow = useCallback(() => {
    clearTimeout(searchTimer.current)
    search(false).catch((error) => showToast(error.message))
  }, [search, showToast])

  function onQueryChange(text) {
    queryRef.current = text
    setQuery(text)
    clearTimeout(searchTimer.current)
    searchTimer.current = setTimeout(searchNow, SEARCH_DEBOUNCE_MS)
  }

  const changeFilters = useCallback((newFilters) => {
    filtersRef.current = newFilters
    setFilters(newFilters)
    searchNow()
  }, [searchNow])

  // Opening a saved search: its query already contains any filters as search
  // terms, so it goes into the search box and the filter panel is cleared.
  const openSavedSearch = useCallback((savedQuery) => {
    queryRef.current = savedQuery
    setQuery(savedQuery)
    filtersRef.current = EMPTY_FILTERS
    setFilters(EMPTY_FILTERS)
    searchNow()
  }, [searchNow])

  // Clicking a tag anywhere = "show only videos with this tag".
  const filterByTag = useCallback((tag) => {
    changeFilters(includeTag(filtersRef.current, tag))
  }, [changeFilters])

  function toggleFilterPanel() {
    setFiltersOpen((open) => {
      storage.set('filters-open', open ? '0' : '1')
      return !open
    })
  }

  // ------------------------------------------------------------------ tagging and rating

  const addTag = useCallback(guard(async (videoId, tag) => {
    await api.addTags([videoId], [tag])
    await refresh()
  }), [guard, refresh])

  const removeTag = useCallback(guard(async (videoId, tag) => {
    await api.removeTags([videoId], [tag])
    await refresh()
  }), [guard, refresh])

  // change is { rating } or { liked }. Patched in place instead of reloading the list.
  const rate = useCallback(guard(async (videoId, change) => {
    await api.rate([videoId], change)
    const items = itemsRef.current.map((video) => (video.id === videoId ? { ...video, ...change } : video))
    itemsRef.current = items
    setResults((previous) => ({ ...previous, items }))
  }), [guard])

  const setSelected = useCallback((videoId, isSelected) => {
    setSelectedIds((previous) => {
      const next = new Set(previous)
      isSelected ? next.add(videoId) : next.delete(videoId)
      return next
    })
  }, [])

  // Add or remove one tag on every selected video.
  const bulkTag = (kind) => guard(async (tag) => {
    if (!tag) return showToast('Type a tag first')
    const videoIds = [...selectedIds]
    await (kind === 'add' ? api.addTags(videoIds, [tag]) : api.removeTags(videoIds, [tag]))
    showToast(kind === 'add'
      ? `Added "${tag}" to ${plural(videoIds.length, 'video')}`
      : `Removed "${tag}" from ${plural(videoIds.length, 'video')}`)
    await refresh()
  })

  // ------------------------------------------------------------------ deleting (only with --allow-delete)

  /** Move videos to the trash after confirming. `description` is used in the question. */
  const deleteVideos = useCallback(guard(async (videoIds, description) => {
    if (!window.confirm(`Move ${description} to the trash?\n\nUntil you empty the trash you can still ` +
      'get it back from the .tagdlna-trash folder in your media folder.')) return false
    const deletedIds = new Set(videoIds)

    // Deleting the video that's playing moves on to the next one (or the previous, or closes).
    let nextPlayingId = playingIdRef.current
    if (deletedIds.has(nextPlayingId)) {
      const list = itemsRef.current
      const index = list.findIndex((video) => video.id === nextPlayingId)
      const survivor = list.slice(index + 1).find((video) => !deletedIds.has(video.id)) ??
        list.slice(0, index).reverse().find((video) => !deletedIds.has(video.id))
      nextPlayingId = survivor ? survivor.id : null
    }

    const response = await api.deleteVideos(videoIds)
    setPlayingId(nextPlayingId)
    setSelectedIds((previous) => new Set([...previous].filter((id) => !deletedIds.has(id))))
    showToast(response.failed.length
      ? `Moved ${plural(response.deleted, 'video')} to the trash; couldn't move ${response.failed.join(', ')}`
      : `Moved ${plural(response.deleted, 'video')} to the trash`)
    await refresh()
  }), [guard, refresh, showToast])

  const deleteOneVideo = useCallback((video) => deleteVideos([video.id], `"${video.title}"`), [deleteVideos])

  const emptyTrash = guard(async () => {
    const trash = overview.trash
    if (!window.confirm(`Permanently delete ${plural(trash.videos, 'file')} (${formatSize(trash.bytes)}) ` +
      "in the trash?\n\nThis can't be undone.")) return false
    const deleted = await api.emptyTrash()
    showToast(`Deleted ${plural(deleted.videos, 'file')}, freed ${formatSize(deleted.bytes)}`)
    await loadOverview()
  })

  // ------------------------------------------------------------------ sidebar and header actions

  const addFolderRule = guard(async (folder, tag) => {
    if (!tag) { showToast('Type a tag first'); return false }
    await api.addRule(folder, tag)
    showToast('Folder tagged')
    await refresh()
  })
  const removeFolderRule = guard(async (folder, tag) => { await api.removeRule(folder, tag); await refresh() })
  const deleteSavedSearch = guard(async (searchId) => { await api.deleteSearch(searchId); await loadOverview() })

  // Saves the search box text plus filters, so the saved search shows exactly what you see.
  const saveSearch = guard(async () => {
    const fullQuery = buildQuery(query, filters)
    if (!fullQuery) return showToast('Type a search or pick some filters first')
    const name = window.prompt('Name for this folder in your player:', fullQuery)
    if (!name) return
    await api.saveSearch(name, fullQuery)
    showToast('Saved')
    await loadOverview()
  })

  async function rescan() {
    setScanning(true)
    try {
      const summary = await api.rescan()
      showToast(`${summary.videos} videos: ${summary.added} new, ${summary.moved} moved, ${summary.removed} removed`)
      await refresh()
    } catch (error) {
      showToast(error.message)
    } finally {
      setScanning(false)
    }
  }

  function toggleGridView() {
    setGridView((isGrid) => {
      storage.set('view', isGrid ? 'list' : 'grid')
      return !isGrid
    })
  }

  // ------------------------------------------------------------------ player

  const { items, total, ids: allResultIds } = results
  const playingIndex = items.findIndex((video) => video.id === playingId)
  // If the playing video drops out of the results (e.g. after re-tagging), keep showing it.
  const playingVideo = playingId === null ? null : (items[playingIndex] ?? lastPlayingVideo.current)
  lastPlayingVideo.current = playingVideo

  const playAt = useCallback((index) => {
    const video = itemsRef.current[index]
    if (video) setPlayingId(video.id)
  }, [])
  const stepPlayer = (direction) => {
    const neighbour = playingIndex >= 0 && items[playingIndex + direction]
    if (neighbour) setPlayingId(neighbour.id)
  }
  const closePlayer = useCallback(() => setPlayingId(null), [])

  // ------------------------------------------------------------------ layout

  return (
    <>
      <Header
        name={overview.name}
        query={query}
        onQueryChange={onQueryChange}
        onSaveSearch={saveSearch}
        onRescan={rescan}
        scanning={scanning}
        filterCount={countFilters(filters)}
        filtersOpen={filtersOpen}
        onToggleFilters={toggleFilterPanel}
      />
      <div className="wrap">
        <Sidebar
          overview={overview}
          onFilterTag={filterByTag}
          onAddRule={addFolderRule}
          onRemoveRule={removeFolderRule}
          onOpenSearch={openSavedSearch}
          onDeleteSearch={deleteSavedSearch}
          onEmptyTrash={emptyTrash}
        />
        <main>
          {filtersOpen && (
            <FilterPanel
              filters={filters}
              tags={overview.tags}
              folders={overview.folders}
              onChange={changeFilters}
              onClose={toggleFilterPanel}
            />
          )}
          <ActiveFilters filters={filters} folders={overview.folders} onChange={changeFilters} />
          <BulkBar
            count={selectedIds.size}
            onAdd={bulkTag('add')}
            onRemove={bulkTag('remove')}
            onClear={() => setSelectedIds(new Set())}
            onDelete={overview.allowDelete
              ? () => deleteVideos([...selectedIds], plural(selectedIds.size, 'selected video'))
              : null}
          />
          <VideoList
            items={items}
            total={total}
            selectedIds={selectedIds}
            thumbs={overview.thumbs}
            grid={gridView}
            onToggleGrid={toggleGridView}
            onSelectAll={() => setSelectedIds((previous) => new Set([...previous, ...allResultIds]))}
            onToggleSelected={setSelected}
            onPlay={playAt}
            onFilterTag={filterByTag}
            onAddTag={addTag}
            onRemoveTag={removeTag}
            onDelete={overview.allowDelete ? deleteOneVideo : null}
            onRate={rate}
            onMore={() => search(true).catch((error) => showToast(error.message))}
          />
        </main>
      </div>

      {/* Suggestions for every "add tag" box (they use list="taglist"). */}
      <datalist id="taglist">
        {overview.tags.map((tag) => <option key={tag.name} value={tag.name} />)}
      </datalist>

      {playingVideo && (
        <Player
          video={playingVideo}
          hasPrev={playingIndex > 0}
          hasNext={playingIndex >= 0 && playingIndex < items.length - 1}
          onPrev={() => stepPlayer(-1)}
          onNext={() => stepPlayer(1)}
          onClose={closePlayer}
          onAddTag={addTag}
          onRemoveTag={removeTag}
          onDelete={overview.allowDelete ? deleteOneVideo : null}
          onRate={rate}
          toast={showToast}
        />
      )}
      <Toast message={toastMessage} />
    </>
  )
}
