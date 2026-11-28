import { useMemo, useState } from "react";
import Icon from "./Icons.jsx";

const PAGE_SIZE = 25;

function compare(a, b) {
  const an = a === null || a === undefined;
  const bn = b === null || b === undefined;
  if (an && bn) return 0;
  if (an) return 1;
  if (bn) return -1;
  if (typeof a === "number" && typeof b === "number") return a - b;
  return String(a).localeCompare(String(b), undefined, { numeric: true, sensitivity: "base" });
}

function csvCell(v) {
  if (v === null || v === undefined) return "";
  const s = String(v);
  return /[",\n\r]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
}

export default function ResultsTable({ columns, rows, truncated }) {
  const [search, setSearch] = useState("");
  const [sort, setSort] = useState({ index: null, dir: "asc" });
  const [page, setPage] = useState(0);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return rows;
    return rows.filter((r) => r.some((v) => v !== null && String(v).toLowerCase().includes(q)));
  }, [rows, search]);

  const sorted = useMemo(() => {
    if (sort.index === null) return filtered;
    const copy = [...filtered].sort((a, b) => compare(a[sort.index], b[sort.index]));
    return sort.dir === "desc" ? copy.reverse() : copy;
  }, [filtered, sort]);

  const pageCount = Math.max(1, Math.ceil(sorted.length / PAGE_SIZE));
  const current = Math.min(page, pageCount - 1);
  const visible = sorted.slice(current * PAGE_SIZE, (current + 1) * PAGE_SIZE);

  const toggleSort = (index) => {
    setPage(0);
    setSort((s) => {
      if (s.index !== index) return { index, dir: "asc" };
      if (s.dir === "asc") return { index, dir: "desc" };
      return { index: null, dir: "asc" };
    });
  };

  const downloadCsv = () => {
    const lines = [columns.map(csvCell).join(","), ...sorted.map((r) => r.map(csvCell).join(","))];
    const url = URL.createObjectURL(new Blob([lines.join("\n")], { type: "text/csv;charset=utf-8" }));
    const a = document.createElement("a");
    a.href = url;
    a.download = "query_results.csv";
    a.click();
    URL.revokeObjectURL(url);
  };

  const from = sorted.length === 0 ? 0 : current * PAGE_SIZE + 1;
  const to = Math.min((current + 1) * PAGE_SIZE, sorted.length);

  return (
    <div className="results">
      <div className="table-tools">
        <label className="search">
          <Icon name="search" size={16} />
          <input
            type="search"
            value={search}
            onChange={(e) => {
              setSearch(e.target.value);
              setPage(0);
            }}
            placeholder="Search in results"
            aria-label="Search in results"
          />
        </label>
        <button type="button" className="ghost-btn" onClick={downloadCsv}>
          <Icon name="download" size={16} /> Download CSV
        </button>
      </div>

      <div className="scroll-x table-frame">
        <table className="data">
          <thead>
            <tr>
              {columns.map((c, i) => (
                <th key={c} aria-sort={sort.index === i ? (sort.dir === "asc" ? "ascending" : "descending") : "none"}>
                  <button type="button" className="th-btn" onClick={() => toggleSort(i)}>
                    {c}
                    <span className={`sort-mark${sort.index === i ? " on" : ""}`}>
                      {sort.index === i ? (sort.dir === "asc" ? "↑" : "↓") : "↕"}
                    </span>
                  </button>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {visible.length === 0 ? (
              <tr>
                <td colSpan={columns.length} className="empty-cell">
                  No rows match "{search}".
                </td>
              </tr>
            ) : (
              visible.map((row, ri) => (
                <tr key={ri}>
                  {row.map((v, ci) => (
                    <td key={ci} className={typeof v === "number" ? "num" : ""}>
                      {v === null ? <span className="null">null</span> : String(v)}
                    </td>
                  ))}
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>

      <div className="table-foot">
        <span>
          {sorted.length === 0 ? "0 rows" : `${from.toLocaleString()} to ${to.toLocaleString()} of ${sorted.length.toLocaleString()} rows`}
          {truncated ? " (result limit reached)" : ""}
        </span>
        {pageCount > 1 && (
          <div className="pager">
            <button type="button" className="ghost-btn" disabled={current === 0} onClick={() => setPage(current - 1)}>
              Previous
            </button>
            <span>
              {current + 1} / {pageCount}
            </span>
            <button type="button" className="ghost-btn" disabled={current >= pageCount - 1} onClick={() => setPage(current + 1)}>
              Next
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
