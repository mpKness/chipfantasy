import {
  ColumnDef,
  flexRender,
  getCoreRowModel,
  getPaginationRowModel,
  getSortedRowModel,
  getFilteredRowModel,
  SortingState,
  useReactTable,
} from "@tanstack/react-table";
import { ReactNode, useState } from "react";
import { Row } from "../api";

export type Col = ColumnDef<Row, unknown> & { numeric?: boolean };

interface Props {
  rows: Row[];
  columns: Col[];
  initialSort?: SortingState;
  pageSize?: number;
  search?: boolean;
  onRowClick?: (r: Row) => void;
  selected?: (r: Row) => boolean;
  toolbar?: ReactNode;
  csvName?: string;
}

function toCsv(rows: Row[]): string {
  if (!rows.length) return "";
  const keys = Object.keys(rows[0]);
  const esc = (v: unknown) => {
    const s = v === null || v === undefined ? "" : String(v);
    return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
  };
  return [keys.join(","), ...rows.map((r) => keys.map((k) => esc(r[k])).join(","))].join("\n");
}

export default function DataTable({
  rows, columns, initialSort = [], pageSize = 50, search = true, onRowClick, selected, toolbar, csvName,
}: Props) {
  const [sorting, setSorting] = useState<SortingState>(initialSort);
  const [filter, setFilter] = useState("");
  const table = useReactTable({
    data: rows,
    columns,
    state: { sorting, globalFilter: filter },
    onSortingChange: setSorting,
    onGlobalFilterChange: setFilter,
    getCoreRowModel: getCoreRowModel(),
    getSortedRowModel: getSortedRowModel(),
    getFilteredRowModel: getFilteredRowModel(),
    getPaginationRowModel: getPaginationRowModel(),
    initialState: { pagination: { pageSize } },
    sortDescFirst: true,
  });
  const shown = table.getFilteredRowModel().rows.length;

  const download = () => {
    const data = table.getSortedRowModel().rows.map((r) => r.original);
    const url = URL.createObjectURL(new Blob([toCsv(data)], { type: "text/csv" }));
    const a = Object.assign(document.createElement("a"), { href: url, download: `${csvName}.csv` });
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div className="table-wrap">
      <div className="toolbar">
        {toolbar}
        {search && (
          <input
            className="search"
            placeholder="Search…"
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
          />
        )}
        <span className="muted count">{shown.toLocaleString()} rows</span>
        {csvName && (
          <button className="link" onClick={download}>
            Download CSV
          </button>
        )}
      </div>
      <div className="table-scroll">
        <table>
          <thead>
            {table.getHeaderGroups().map((hg) => (
              <tr key={hg.id}>
                {hg.headers.map((h) => {
                  const numeric = (h.column.columnDef as Col).numeric;
                  const dir = h.column.getIsSorted();
                  return (
                    <th
                      key={h.id}
                      className={(numeric ? "num " : "") + (h.column.getCanSort() ? "sortable" : "")}
                      onClick={h.column.getToggleSortingHandler()}
                      aria-sort={dir === "asc" ? "ascending" : dir === "desc" ? "descending" : "none"}
                    >
                      {flexRender(h.column.columnDef.header, h.getContext())}
                      <span className="sort-ind">{dir === "asc" ? " ▲" : dir === "desc" ? " ▼" : ""}</span>
                    </th>
                  );
                })}
              </tr>
            ))}
          </thead>
          <tbody>
            {table.getRowModel().rows.map((r) => (
              <tr
                key={r.id}
                className={(onRowClick ? "clickable " : "") + (selected?.(r.original) ? "selected" : "")}
                onClick={onRowClick ? () => onRowClick(r.original) : undefined}
              >
                {r.getVisibleCells().map((c) => (
                  <td key={c.id} className={(c.column.columnDef as Col).numeric ? "num" : ""}>
                    {flexRender(c.column.columnDef.cell, c.getContext())}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {table.getPageCount() > 1 && (
        <div className="pager">
          <button onClick={() => table.previousPage()} disabled={!table.getCanPreviousPage()}>
            ‹ Prev
          </button>
          <span className="muted">
            Page {table.getState().pagination.pageIndex + 1} of {table.getPageCount()}
          </span>
          <button onClick={() => table.nextPage()} disabled={!table.getCanNextPage()}>
            Next ›
          </button>
        </div>
      )}
    </div>
  );
}

/** Shorthand for a plain column. */
export function col(
  key: string,
  header: string,
  opts: { numeric?: boolean; cell?: (v: Row[string], r: Row) => ReactNode; sort?: boolean } = {},
): Col {
  return {
    id: key,
    accessorFn: (r) => r[key],
    header,
    numeric: opts.numeric,
    enableSorting: opts.sort ?? true,
    sortUndefined: "last",
    cell: opts.cell ? (c) => opts.cell!(c.getValue() as Row[string], c.row.original) : (c) => c.getValue() as ReactNode,
  };
}
