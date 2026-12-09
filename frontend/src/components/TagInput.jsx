import { useState } from 'react'

/**
 * "+ add tag" box: type and press Enter. Suggests existing tags through the
 * page-wide <datalist id="taglist"> that App renders.
 *
 * onAdd(tag) should resolve to true on success; only then is the box cleared,
 * so a failed add leaves your text in place.
 */
export default function TagInput({ onAdd, className = 'tag-input', placeholder = '+ add tag' }) {
  const [text, setText] = useState('')

  async function onKeyDown(event) {
    if (event.key !== 'Enter') return
    const tag = text.trim()
    if (!tag) return
    if (await onAdd(tag)) setText('')
  }

  return (
    <input
      className={className}
      list="taglist"
      placeholder={placeholder}
      value={text}
      onChange={(event) => setText(event.target.value)}
      onKeyDown={onKeyDown}
    />
  )
}
