import { Fragment, type ReactNode } from "react";

export interface Column<Row> {
  title: string;
  kind?: "lead" | "number" | "action";
  cell: (row: Row) => ReactNode;
}

export function DataTable<Row>({
  label,
  rows,
  columns,
  rowKey,
  detail,
}: {
  label: string;
  rows: readonly Row[];
  columns: readonly Column<Row>[];
  rowKey: (row: Row) => string;
  detail?: (row: Row) => ReactNode;
}) {
  return (
    <div className="table" role="region" aria-label={label} tabIndex={0}>
      <table role="table">
        <thead role="rowgroup">
          <tr role="row">
            {columns.map(({ title, kind }) => (
              <th key={title} role="columnheader" className={kind}>
                {kind === "action" ? <span className="vh">{title}</span> : title}
              </th>
            ))}
          </tr>
        </thead>
        <tbody role="rowgroup">
          {rows.map((row) => {
            const more = detail?.(row);
            return (
              <Fragment key={rowKey(row)}>
                <tr role="row" className={more ? "with-detail" : undefined}>
                  {columns.map(({ title, kind, cell }) => (
                    <td
                      key={title}
                      role="cell"
                      className={kind}
                      data-label={kind === "lead" || kind === "action" ? undefined : title}
                    >
                      {cell(row)}
                    </td>
                  ))}
                </tr>
                {more && (
                  <tr role="row" className="detail">
                    <td role="cell" colSpan={columns.length}>
                      {more}
                    </td>
                  </tr>
                )}
              </Fragment>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
