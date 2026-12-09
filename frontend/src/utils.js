/** Small helpers shared by the components. */

/**
 * localStorage that never throws. It can be unavailable (private windows,
 * blocked site data), and a remembered preference isn't worth crashing over.
 */
export const storage = {
  get(key) { try { return localStorage.getItem(key) } catch { return null } },
  set(key, value) { try { localStorage.setItem(key, value) } catch { /* ignore */ } },
  del(key) { try { localStorage.removeItem(key) } catch { /* ignore */ } },
}

/** 1536 -> "1.5 KB" */
export function formatSize(bytes) {
  const units = ['B', 'KB', 'MB', 'GB', 'TB']
  let unitIndex = 0
  while (bytes >= 1024 && unitIndex < units.length - 1) { bytes /= 1024; unitIndex++ }
  return bytes.toFixed(unitIndex ? 1 : 0) + ' ' + units[unitIndex]
}

/** plural(1, 'video') -> "1 video", plural(3, 'video') -> "3 videos" */
export function plural(count, word) {
  return `${count} ${word}${count === 1 ? '' : 's'}`
}
