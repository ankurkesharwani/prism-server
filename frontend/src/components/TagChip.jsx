const AUTO_TAG_HINT = 'Automatic tag (from folder name, filename or a folder rule)'

/**
 * A tag pill. Clicking it calls onClick (e.g. filter by tag). Manual tags get a
 * small ✕ that calls onRemove; automatic tags (shown grey) can't be removed one
 * at a time because the server would just add them back.
 *
 * Rendered as a <button> when clickable, otherwise a plain <span>.
 */
export default function TagChip({ name, auto = false, count, onClick, onRemove }) {
  const Element = onClick ? 'button' : 'span'
  return (
    <Element
      type={onClick ? 'button' : undefined}
      className={'chip' + (auto ? ' auto' : '')}
      title={auto ? AUTO_TAG_HINT : undefined}
      onClick={onClick ? () => onClick(name) : undefined}
    >
      {name}
      {count !== undefined && <span className="n">{count}</span>}
      {!auto && onRemove && (
        <span
          className="x"
          role="button"
          title="Remove tag"
          // stopPropagation: removing a tag shouldn't also trigger the chip's own click (filtering)
          onClick={(event) => { event.stopPropagation(); onRemove(name) }}
        >
          ✕
        </span>
      )}
    </Element>
  )
}
