/**
 * The mockup's table. columns: `{ key, label, className, render(row), cardLabel }`; rows: objects, or
 * `{ group: text }` for a group line. `stack` turns rows into cards on a phone; `empty` shows when no row.
 */
export default function DataTable({ columns, rows, rowKey = (r, i) => r.id ?? i, stack = true, empty, className = '', caption }) {
  if (!rows.length && empty) return empty
  return (
    <div className="scroll">
      <table className={`tbl ${stack ? 'stack' : ''} ${className}`.trim()}>
        {caption ? <caption className="sr-only">{caption}</caption> : null}
        <thead>
          <tr>
            {columns.map((c) => (
              <th key={c.key} className={c.className} scope="col">{c.label}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, i) =>
            row && row.group !== undefined ? (
              <tr key={`group:${row.group}`} className="grp">
                <td colSpan={columns.length}>{row.group}</td>
              </tr>
            ) : (
              <tr key={rowKey(row, i)}>
                {columns.map((c) => (
                  <td key={c.key} className={c.className} data-l={typeof (c.cardLabel ?? c.label) === 'string' ? (c.cardLabel ?? c.label) : undefined}>
                    {c.render ? c.render(row) : row[c.key]}
                  </td>
                ))}
              </tr>
            ),
          )}
        </tbody>
      </table>
    </div>
  )
}
