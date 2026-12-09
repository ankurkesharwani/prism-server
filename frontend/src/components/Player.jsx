/**
 * Full-screen in-browser player: prev/next through the current results,
 * resume where you left off, autoplay next, ← / → skipping (useArrowSeek),
 * and rating/tagging/deleting while you watch.
 *
 * The browser plays the same /media/<id>/<name> URL that DLNA players use,
 * so whatever the browser supports (usually MP4/H.264 and WebM) plays here.
 */
import { useEffect, useRef, useState } from 'react'
import { fileName, mediaUrl } from '../api.js'
import { storage } from '../utils.js'
import { useArrowSeek } from '../hooks/useArrowSeek.js'
import TagChip from './TagChip.jsx'
import TagInput from './TagInput.jsx'
import RatingControls from './Rating.jsx'

const SAVE_POSITION_EVERY_MS = 4000
const positionKey = (videoId) => 'pos:' + videoId  // localStorage key for a video's resume position

// Remember the position, unless we're right at the start or near the end
// (then there's nothing worth resuming).
function savePosition(videoElement, videoId) {
  const { currentTime, duration } = videoElement
  if (videoId && duration && currentTime > 5 && currentTime < duration - 10) {
    storage.set(positionKey(videoId), currentTime)
  }
}

export default function Player({
  video, hasPrev, hasNext, onPrev, onNext, onClose, onAddTag, onRemoveTag, onDelete, onRate, toast,
}) {
  const videoRef = useRef(null)
  const currentIdRef = useRef(video.id)  // the id of the video the <video> element is playing
  const lastSavedAt = useRef(0)
  const [cantPlay, setCantPlay] = useState(false)
  const [autoNext, setAutoNext] = useState(() => storage.get('autonext') === '1')
  const seekHint = useArrowSeek(videoRef)
  const src = mediaUrl(video)

  // Load the video. src is set by hand rather than as a JSX prop so that the
  // cleanup below runs *before* the element switches to the next video, while
  // it still knows the old video's position.
  useEffect(() => {
    const videoElement = videoRef.current
    const videoId = video.id
    currentIdRef.current = videoId
    setCantPlay(false)
    videoElement.src = src
    videoElement.play().catch(() => {}) // autoplay can be blocked; the user can press play
    return () => savePosition(videoElement, videoId)
  }, [src, video.id])

  // When the player closes, stop downloading the video.
  useEffect(() => {
    const videoElement = videoRef.current
    return () => { videoElement.pause(); videoElement.removeAttribute('src'); videoElement.load() }
  }, [])

  // Escape closes; the page behind mustn't scroll while the player is open.
  useEffect(() => {
    const onKeyDown = (event) => { if (event.key === 'Escape') onClose() }
    document.addEventListener('keydown', onKeyDown)
    document.body.style.overflow = 'hidden'
    return () => {
      document.removeEventListener('keydown', onKeyDown)
      document.body.style.overflow = ''
    }
  }, [onClose])

  // Duration is known now, so we can check whether a saved position makes sense.
  function onLoadedMetadata(event) {
    const videoElement = event.currentTarget
    const savedPosition = Number(storage.get(positionKey(currentIdRef.current))) || 0
    if (savedPosition > 5 && savedPosition < videoElement.duration - 10) {
      videoElement.currentTime = savedPosition
      toast('Resuming where you left off')
    }
  }

  // timeupdate fires several times a second; only save every few seconds.
  function onTimeUpdate(event) {
    const now = Date.now()
    if (now - lastSavedAt.current > SAVE_POSITION_EVERY_MS) {
      lastSavedAt.current = now
      savePosition(event.currentTarget, currentIdRef.current)
    }
  }

  function onEnded() {
    storage.del(positionKey(currentIdRef.current)) // watched to the end: start from the beginning next time
    if (autoNext) onNext()
  }

  function toggleAutoNext(event) {
    setAutoNext(event.target.checked)
    storage.set('autonext', event.target.checked ? '1' : '0')
  }

  return (
    <div className="player">
      <div className="top">
        <button type="button" onClick={onPrev} disabled={!hasPrev}>⏮ Prev</button>
        <span className="player-title" title={video.path}>{video.title}</span>
        <button type="button" onClick={onNext} disabled={!hasNext}>Next ⏭</button>
        {onDelete && (
          <button type="button" className="danger" title="Move this video to the trash and play the next one"
            onClick={() => onDelete(video)}>🗑 Delete</button>
        )}
        <button type="button" onClick={onClose}>✕ Close</button>
      </div>
      {cantPlay && (
        <div className="player-error">
          This browser can't play this file (common with MKV, AVI, WMV or H.265/HEVC). Play it from your DLNA
          player instead, or <a href={src}>download it</a>.
        </div>
      )}
      <div className="player-stage">
        <video
          ref={videoRef}
          className="player-video"
          controls
          playsInline
          preload="metadata"
          onLoadedMetadata={onLoadedMetadata}
          onTimeUpdate={onTimeUpdate}
          onEnded={onEnded}
          onError={() => setCantPlay(true)}
        />
        {seekHint && (
          // key changes on every press, which restarts the CSS fade animation
          <div key={seekHint.key} className={'seek-hint ' + (seekHint.dir > 0 ? 'fwd' : 'back')}>
            {seekHint.dir > 0 ? `${seekHint.seconds}s ⏩` : `⏪ ${seekHint.seconds}s`}
          </div>
        )}
      </div>
      <div className="bottom">
        <RatingControls video={video} onRate={onRate} />
        <div className="chips">
          {video.tags.map((tag) => (
            <TagChip key={tag.name} name={tag.name} auto={tag.auto} onRemove={(name) => onRemoveTag(video.id, name)} />
          ))}
        </div>
        {/* key: a fresh, empty input for each video */}
        <TagInput key={video.id} onAdd={(tag) => onAddTag(video.id, tag)} />
        <span className="spacer" />
        <label className="muted">
          <input type="checkbox" checked={autoNext} onChange={toggleAutoNext} /> Autoplay next
        </label>
        <a href={src} target="_blank" rel="noreferrer" download={fileName(video.path)}>Download</a>
      </div>
    </div>
  )
}
