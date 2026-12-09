/**
 * The search results: a summary bar, the list (or grid) of VideoCards, and
 * "Show more" when only part of the results has been loaded.
 */
import { plural } from '../utils.js'
import VideoCard from './VideoCard.jsx'

export default function VideoList({
  items, total, selectedIds, thumbs, grid,
  onToggleGrid, onSelectAll, onToggleSelected, onPlay, onFilterTag, onAddTag, onRemoveTag, onDelete, onRate, onMore,
}) {
  return (
    <>
      <div className="bar">
        <span>
          {plural(total, 'video')}
          {items.length < total && ` (showing ${items.length})`}
        </span>
        <span>
          <button type="button" onClick={onToggleGrid}>{grid ? 'List view' : 'Grid view'}</button>{' '}
          <button type="button" onClick={onSelectAll}>Select all results</button>
        </span>
      </div>
      <div className={'results' + (grid ? ' grid' : '')}>
        {items.length
          ? items.map((video, index) => (
            <VideoCard
              key={video.id}
              video={video}
              index={index}
              selected={selectedIds.has(video.id)}
              thumbs={thumbs}
              onToggleSelected={onToggleSelected}
              onPlay={onPlay}
              onFilterTag={onFilterTag}
              onAddTag={onAddTag}
              onRemoveTag={onRemoveTag}
              onDelete={onDelete}
              onRate={onRate}
            />
          ))
          : <p className="muted">No videos match.</p>}
      </div>
      {items.length < total && (
        <button type="button" className="more" onClick={onMore}>Show more</button>
      )}
    </>
  )
}
