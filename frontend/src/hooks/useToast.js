import { useCallback, useEffect, useRef, useState } from 'react'

/**
 * State for a toast message that hides itself after `durationMs`.
 *
 *   const [message, showToast] = useToast()
 *   showToast('Saved')        // ...and render <Toast message={message} />
 *
 * Showing a new message restarts the timer.
 */
export function useToast(durationMs = 2500) {
  const [message, setMessage] = useState(null)
  const hideTimer = useRef(null)

  const showToast = useCallback((text) => {
    setMessage(String(text))
    clearTimeout(hideTimer.current)
    hideTimer.current = setTimeout(() => setMessage(null), durationMs)
  }, [durationMs])

  useEffect(() => () => clearTimeout(hideTimer.current), [])

  return [message, showToast]
}
