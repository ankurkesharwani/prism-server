import { useState } from 'react'
import { EMPTY_FILTERS, LIKE_OPTIONS, RATING_OPTIONS, SORT_OPTIONS, countFilters, cycleTag } from '../filters.js'

const TAG_SEARCH_MIN = 15 // show a "find tag" box when there are more tags than this

function Select({ label, value, options, onChange }) {
  return (
    <label className="filter-field">
      <span>{label}</span>
      <select value={value} onChange={(e) => onChange(e.target.value)}>
        {options.map(([v, text]) => <option key={v} value={v}>{text}</option>)}
      </select>
    </label>
  )
}

function TagFilter({ tags, filters, onChange }) {
  const [find, setFind] = useState('')
  const needle = find.trim().toLowerCase()
  const picked = new Set([...filters.include, ...filters.exclude])
  // Tags in use stay visible even when they don't match the find box.
  const shown = tags.filter((t) => !needle || t.name.includes(needle) || picked.has(t.name))

  return (
    <div className="filter-tags">
      <div className="filter-tags-head">
        <span>Tags <span className="muted">— click once to require, twice to exclude</span></span>
        {tags.length > TAG_SEARCH_MIN && (
          <input type="search" placeholder="Find a tag" value={find} onChange={(e) => setFind(e.target.value)} />
        )}
      </div>
      <div className="chips">
        {shown.map((t) => {
          const state = filters.include.includes(t.name) ? 'inc' : filters.exclude.includes(t.name) ? 'exc' : ''
          return (
            <button
              key={t.name}
              type="button"
              className={'chip filter-chip ' + state}
              title={state === 'inc' ? 'Required: click to exclude' : state === 'exc' ? 'Excluded: click to clear' : 'Click to require'}
              onClick={() => onChange(cycleTag(filters, t.name))}
            >
              {state === 'inc' ? '✓ ' : state === 'exc' ? '✕ ' : ''}{t.name} <span className="n">{t.count}</span>
            </button>
          )
        })}
        {!shown.length && <span className="muted">{tags.length ? 'No matching tags' : 'No tags yet'}</span>}
      </div>
    </div>
  )
}

/** Summary of active filters as removable chips; shown even when the panel is closed. */
export function ActiveFilters({ filters, folders, onChange }) {
  const chips = []
  const set = (patch) => onChange({ ...filters, ...patch })
  filters.include.forEach((t) => chips.push([`tag: ${t}`, () => set({ include: filters.include.filter((x) => x !== t) })]))
  filters.exclude.forEach((t) => chips.push([`not: ${t}`, () => set({ exclude: filters.exclude.filter((x) => x !== t) })]))
  if (filters.rating) chips.push([RATING_OPTIONS.find(([v]) => v === filters.rating)[1], () => set({ rating: '' })])
  if (filters.like) chips.push([LIKE_OPTIONS.find(([v]) => v === filters.like)[1], () => set({ like: '' })])
  if (filters.folder) {
    const missing = folders.length && !folders.includes(filters.folder)
    chips.push([`in: ${filters.folder}${missing ? ' (not found)' : ''}`, () => set({ folder: '' })])
  }
  if (!chips.length) return null

  return (
    <div className="active-filters chips">
      {chips.map(([label, remove]) => (
        <span key={label} className="chip active-chip">
          {label}
          <span className="x" role="button" title="Remove filter" onClick={remove}>✕</span>
        </span>
      ))}
      <button type="button" className="link-btn" onClick={() => onChange({ ...EMPTY_FILTERS, sort: filters.sort })}>
        Clear filters
      </button>
    </div>
  )
}

export default function FilterPanel({ filters, tags, folders, onChange, onClose }) {
  const set = (patch) => onChange({ ...filters, ...patch })
  return (
    <section className="filter-panel">
      <div className="filter-row">
        <Select label="Sort" value={filters.sort} options={SORT_OPTIONS} onChange={(sort) => set({ sort })} />
        <Select label="Rating" value={filters.rating} options={RATING_OPTIONS} onChange={(rating) => set({ rating })} />
        <Select label="Like" value={filters.like} options={LIKE_OPTIONS} onChange={(like) => set({ like })} />
        <Select
          label="Folder"
          value={filters.folder}
          options={[['', 'All folders'], ...folders.map((f) => [f, f])]}
          onChange={(folder) => set({ folder })}
        />
      </div>
      <TagFilter tags={tags} filters={filters} onChange={onChange} />
      <div className="filter-foot">
        <button type="button" disabled={!countFilters(filters) && filters.sort === 'title'}
          onClick={() => onChange(EMPTY_FILTERS)}>Reset all</button>
        <button type="button" onClick={onClose}>Done</button>
      </div>
    </section>
  )
}
