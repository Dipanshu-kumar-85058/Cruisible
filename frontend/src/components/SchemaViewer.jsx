import { useState } from "react";
import Icon from "./Icons.jsx";

export default function SchemaViewer({ tables }) {
  const [open, setOpen] = useState(() => (tables?.length === 1 ? tables[0].name : null));

  if (!tables?.length) return <p className="rail-muted">No tables found.</p>;

  return (
    <ul className="tables">
      {tables.map((t) => {
        const isOpen = open === t.name;
        return (
          <li key={t.name} className={isOpen ? "open" : ""}>
            <button
              type="button"
              className="table-head"
              aria-expanded={isOpen}
              onClick={() => setOpen(isOpen ? null : t.name)}
            >
              <Icon name="chevron" size={14} className="chev" />
              <span className="table-title">{t.name}</span>
              <span className="table-count">{t.row_count.toLocaleString()}</span>
            </button>
            {isOpen && (
              <div className="table-body">
                <ul className="cols">
                  {t.columns.map((c) => (
                    <li key={c.name}>
                      <span className="col-name">{c.name}</span>
                      <span className="col-type">{c.type.toLowerCase()}</span>
                    </li>
                  ))}
                </ul>
                <p className="rail-muted">
                  {t.row_count.toLocaleString()} rows, {t.columns.length} columns
                </p>
              </div>
            )}
          </li>
        );
      })}
    </ul>
  );
}
