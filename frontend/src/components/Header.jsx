/** The sticky top bar: server name, search box, Filters toggle, Save search and Rescan. */
export default function Header({
  name, query, onQueryChange, onSaveSearch, onRescan, scanning, filterCount, filtersOpen, onToggleFilters,
}) {
  return (
    <header className="app-header">
      <h1>{name}</h1>
      <input
        className="search-input"
        type="search"
        placeholder='Search: words, tag:name, -exclude, "exact phrase"'
        autoComplete="off"
        value={query}
        onChange={(event) => onQueryChange(event.target.value)}
      />
      <button
        type="button"
        className={'filters-btn' + (filtersOpen ? ' open' : '')}
        aria-expanded={filtersOpen}
        onClick={onToggleFilters}
      >
        ⚙ Filters{filterCount ? <span className="badge">{filterCount}</span> : null}
      </button>
      <button type="button" title="Show this search (with filters) as a folder in your player" onClick={onSaveSearch}>
        Save search
      </button>
      <button type="button" onClick={onRescan} disabled={scanning}>
        {scanning ? 'Scanning...' : 'Rescan'}
      </button>
    </header>
  )
}
