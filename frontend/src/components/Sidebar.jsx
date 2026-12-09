/**
 * The left column: all tags, folder rules, saved searches and (with
 * --allow-delete) the trash. Everything shown comes from GET /api/state.
 */
import { useEffect, useState } from 'react'
import { formatSize, plural } from '../utils.js'
import TagChip from './TagChip.jsx'

/** Every tag with its video count. Clicking one filters by it. */
function TagCloud({ tags, onFilter }) {
  return (
    <section>
      <h2>Tags</h2>
      <div className="chips">
        {tags.length
          ? tags.map((tag) => <TagChip key={tag.name} name={tag.name} count={tag.count} onClick={onFilter} />)
          : <span className="muted">No tags yet</span>}
      </div>
    </section>
  )
}

/** "Every video in <folder> gets <tag>" rules: a form to add one and the list of existing ones. */
function FolderRules({ folders, rules, onAddRule, onRemoveRule }) {
  const [folder, setFolder] = useState('')
  const [tag, setTag] = useState('')

  // Keep the selection valid when the folder list changes after a rescan.
  useEffect(() => {
    if (folder && !folders.includes(folder)) setFolder('')
  }, [folders, folder])

  async function apply() {
    if (await onAddRule(folder, tag.trim())) setTag('')
  }

  return (
    <section>
      <h2>Tag a folder (recursive)</h2>
      <select value={folder} onChange={(event) => setFolder(event.target.value)}>
        <option value="">(entire library)</option>
        {folders.map((path) => <option key={path} value={path}>{path}</option>)}
      </select>
      <div className="row">
        <input
          list="taglist"
          placeholder="tag name"
          value={tag}
          onChange={(event) => setTag(event.target.value)}
          onKeyDown={(event) => event.key === 'Enter' && apply()}
        />
        <button type="button" className="primary" onClick={apply}>Apply</button>
      </div>
      <p className="muted">
        Every video in the folder and all its subfolders gets the tag, including videos added later.
      </p>
      <div className="list">
        {rules.map((rule) => (
          <div key={`${rule.folder}\u0000${rule.tag}`}>
            <span>{rule.folder || '(entire library)'} → <b>{rule.tag}</b></span>
            <button type="button" title="Remove rule" onClick={() => onRemoveRule(rule.folder, rule.tag)}>✕</button>
          </div>
        ))}
      </div>
    </section>
  )
}

/** Saved searches: click to run one, ✕ to delete it. Each is also a folder in the player. */
function SavedSearches({ searches, onOpen, onDelete }) {
  return (
    <section>
      <h2>Saved searches</h2>
      <div className="list">
        {searches.length
          ? searches.map((search) => (
            <div key={search.id}>
              <a href="#" onClick={(event) => { event.preventDefault(); onOpen(search.query) }}>{search.name}</a>
              <button type="button" title="Delete" onClick={() => onDelete(search.id)}>✕</button>
            </div>
          ))
          : <span className="muted">None yet</span>}
      </div>
      <p className="muted">
        These show up in your player under <b>Saved Searches</b>, along with your latest search here.
      </p>
    </section>
  )
}

/** How much is in the trash, with a button to empty it for good. */
function Trash({ trash, onEmpty }) {
  return (
    <section>
      <h2>Trash</h2>
      <div className="list">
        <div>
          <span>{trash.videos ? `${plural(trash.videos, 'file')} · ${formatSize(trash.bytes)}` : 'Empty'}</span>
          <button type="button" className="danger" disabled={!trash.videos} onClick={onEmpty}>Empty trash</button>
        </div>
      </div>
      <p className="muted">
        Deleted videos wait in the <b>.tagdlna-trash</b> folder inside your media folder. Move a file back
        out of it to restore it (its manual tags are not kept).
      </p>
    </section>
  )
}

export default function Sidebar({
  overview, onFilterTag, onAddRule, onRemoveRule, onOpenSearch, onDeleteSearch, onEmptyTrash,
}) {
  return (
    <aside>
      <TagCloud tags={overview.tags} onFilter={onFilterTag} />
      <FolderRules folders={overview.folders} rules={overview.rules} onAddRule={onAddRule} onRemoveRule={onRemoveRule} />
      <SavedSearches searches={overview.searches} onOpen={onOpenSearch} onDelete={onDeleteSearch} />
      {overview.allowDelete && overview.trash && <Trash trash={overview.trash} onEmpty={onEmptyTrash} />}
    </aside>
  )
}
