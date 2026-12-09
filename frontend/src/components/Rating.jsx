import { useState } from 'react'

/** Five clickable stars. Clicking the current rating again clears it. */
export function StarRating({ value, onChange }) {
  const [hover, setHover] = useState(0)
  const shown = hover || value
  return (
    <span className="stars" onMouseLeave={() => setHover(0)} role="radiogroup" aria-label="Rating">
      {[1, 2, 3, 4, 5].map((n) => (
        <button
          key={n}
          type="button"
          role="radio"
          aria-checked={value === n}
          className={'star' + (n <= shown ? ' on' : '') + (hover ? ' preview' : '')}
          title={value === n ? 'Clear rating' : `${n} star${n === 1 ? '' : 's'}`}
          onMouseEnter={() => setHover(n)}
          onClick={() => onChange(value === n ? 0 : n)}
        >
          ★
        </button>
      ))}
    </span>
  )
}

/** 👍 / 👎 toggles. liked is 1 (liked), -1 (disliked) or 0. */
export function LikeButtons({ value, onChange }) {
  return (
    <span className="likes">
      <button
        type="button"
        className={'like' + (value > 0 ? ' on' : '')}
        aria-pressed={value > 0}
        title={value > 0 ? 'Remove like' : 'Like'}
        onClick={() => onChange(value > 0 ? 0 : 1)}
      >
        👍
      </button>
      <button
        type="button"
        className={'dislike' + (value < 0 ? ' on' : '')}
        aria-pressed={value < 0}
        title={value < 0 ? 'Remove dislike' : 'Dislike'}
        onClick={() => onChange(value < 0 ? 0 : -1)}
      >
        👎
      </button>
    </span>
  )
}

/** Stars plus like/dislike for one video. onRate(id, { rating } | { liked }). */
export default function RatingControls({ video, onRate }) {
  return (
    <span className="rating-controls">
      <StarRating value={video.rating} onChange={(rating) => onRate(video.id, { rating })} />
      <LikeButtons value={video.liked} onChange={(liked) => onRate(video.id, { liked })} />
    </span>
  )
}
