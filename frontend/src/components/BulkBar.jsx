/**
 * Shown while videos are selected (checkboxes or "Select all results"):
 * add or remove one tag on all of them, clear the selection, or delete them.
 */
import { useState } from 'react'

export default function BulkBar({ count, onAdd, onRemove, onClear, onDelete }) {
  const [tag, setTag] = useState('')
  if (!count) return null

  return (
    <div className="bulk">
      <b>{count} selected</b>
      <input list="taglist" placeholder="tag for selected videos" value={tag}
        onChange={(event) => setTag(event.target.value)} />
      <button type="button" className="primary" onClick={() => onAdd(tag.trim())}>Add tag</button>
      <button type="button" onClick={() => onRemove(tag.trim())}>Remove tag</button>
      <button type="button" onClick={onClear}>Clear selection</button>
      {onDelete && <button type="button" className="danger" onClick={onDelete}>🗑 Delete selected</button>}
    </div>
  )
}
