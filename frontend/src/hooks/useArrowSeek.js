import { useEffect, useRef, useState } from 'react'

const STEP_SECONDS = 10      // first press skips 10s, the next 20s, then 30s, ...
const CHAIN_MS = 1000        // presses closer together than this keep growing the skip
const HINT_MS = 800          // how long the "+20s" hint stays on screen

// Arrow keys typed into a text box move the cursor, not the video.
function isTyping(el) {
  return el instanceof HTMLElement &&
    (el.isContentEditable || el.tagName === 'TEXTAREA' || el.tagName === 'SELECT' ||
      (el.tagName === 'INPUT' && !['checkbox', 'radio', 'button', 'range'].includes(el.type)))
}

/**
 * ← / → skip the video in `videoRef` backward / forward. Quick successive presses
 * in the same direction skip further each time, in arithmetic progression:
 * 10s, 20s, 30s, ... Changing direction or pausing for a second starts over at 10s.
 *
 * Returns the hint to show, e.g. { dir: 1, seconds: 20 }, or null.
 */
export function useArrowSeek(videoRef) {
  const chain = useRef({ dir: 0, presses: 0, at: 0 })
  const hintTimer = useRef(null)
  const [hint, setHint] = useState(null)

  useEffect(() => {
    function onKey(e) {
      if (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight') return
      if (e.altKey || e.ctrlKey || e.metaKey || e.shiftKey || isTyping(e.target)) return
      const el = videoRef.current
      if (!el || !Number.isFinite(el.duration)) return

      // Take over from the browser's own video controls, which also seek on arrows.
      e.preventDefault()
      e.stopPropagation()
      if (e.repeat) return // holding the key down shouldn't escalate wildly

      const dir = e.key === 'ArrowRight' ? 1 : -1
      const now = performance.now()
      const c = chain.current
      c.presses = c.dir === dir && now - c.at < CHAIN_MS ? c.presses + 1 : 1
      c.dir = dir
      c.at = now

      const seconds = c.presses * STEP_SECONDS
      el.currentTime = Math.min(Math.max(el.currentTime + dir * seconds, 0), el.duration)

      setHint({ dir, seconds, key: now })
      clearTimeout(hintTimer.current)
      hintTimer.current = setTimeout(() => setHint(null), HINT_MS)
    }

    // Capture phase, so we see the key before the focused <video> element does.
    window.addEventListener('keydown', onKey, true)
    return () => {
      window.removeEventListener('keydown', onKey, true)
      clearTimeout(hintTimer.current)
    }
  }, [videoRef])

  return hint
}
