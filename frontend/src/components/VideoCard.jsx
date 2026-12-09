/**
 * One video in the results: checkbox, thumbnail, title, path, rating, tags.
 *
 * Wrapped in React.memo: with hundreds of cards on screen, only cards whose
 * props actually changed re-render. That's why App passes stable (useCallback)
 * functions down and the card calls them with its own video id.
 */
import { memo, useState } from 'react'
import { thumbUrl } from '../api.js'
import { formatSize } from '../utils.js'
import TagChip from './TagChip.jsx'
import TagInput from './TagInput.jsx'
import RatingControls from './Rating.jsx'

/** The clickable thumbnail. Shows a plain tile when thumbnails are off or the image fails. */
function Thumbnail({ video, enabled, onPlay }) {
  const [failed, setFailed] = useState(false)
  return (
    <button type="button" className="thumb" title="Play" onClick={onPlay}>
      {enabled && !failed && (
        <img loading="lazy" src={thumbUrl(video)} alt="" onError={() => setFailed(true)} />
      )}
    </button>
  )
}

function VideoCard({
  video, index, selected, thumbs, onToggleSelected, onPlay, onFilterTag, onAddTag, onRemoveTag, onDelete, onRate,
}) {
  const play = () => onPlay(index)
  return (
    <div className={'vid' + (selected ? ' sel' : '')}>
      <input type="checkbox" checked={selected} onChange={(event) => onToggleSelected(video.id, event.target.checked)} />
      <Thumbnail video={video} enabled={thumbs} onPlay={play} />
      <div className="main">
        <div className="title-row">
          <div className="title" onClick={play}>{video.title}</div>
          {onDelete && (
            <button type="button" className="icon-btn danger" title="Delete (move to trash)"
              onClick={() => onDelete(video)}>🗑</button>
          )}
        </div>
        <div className="path">{video.path} · {formatSize(video.size)}</div>
        <RatingControls video={video} onRate={onRate} />
        <div className="chips">
          {video.tags.map((tag) => (
            <TagChip
              key={tag.name}
              name={tag.name}
              auto={tag.auto}
              onClick={onFilterTag}
              onRemove={(name) => onRemoveTag(video.id, name)}
            />
          ))}
          <TagInput onAdd={(tag) => onAddTag(video.id, tag)} />
        </div>
      </div>
    </div>
  )
}

export default memo(VideoCard)
