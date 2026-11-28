import { useRef, useState } from "react";
import Icon from "./Icons.jsx";

const ALLOWED = [".csv", ".xlsx", ".xls", ".sqlite", ".sqlite3", ".db"];

/**
 * variant="hero"    large drop zone for the welcome screen
 * variant="compact" file card with Replace / Remove actions (sidebar)
 */
export default function FileUploader({ variant = "hero", onUpload, onReset, uploading, error, maxMb, workspace }) {
  const inputRef = useRef(null);
  const [dragging, setDragging] = useState(false);
  const [localError, setLocalError] = useState("");

  const pick = (file) => {
    if (inputRef.current) inputRef.current.value = "";
    if (!file) return;
    const dot = file.name.lastIndexOf(".");
    const ext = dot >= 0 ? file.name.slice(dot).toLowerCase() : "";
    if (!ALLOWED.includes(ext)) {
      setLocalError(`That file type isn't supported. Use ${ALLOWED.join(", ")}.`);
      return;
    }
    if (maxMb && file.size > maxMb * 1024 * 1024) {
      setLocalError(`That file is larger than the ${maxMb} MB limit.`);
      return;
    }
    setLocalError("");
    onUpload(file);
  };

  const shownError = localError || error;
  const input = (
    <input ref={inputRef} type="file" accept={ALLOWED.join(",")} hidden onChange={(e) => pick(e.target.files?.[0])} />
  );
  const errorEl = shownError && (
    <p className="field-error" role="alert">
      <Icon name="alert" size={15} /> {shownError}
    </p>
  );

  if (variant === "compact" && workspace) {
    return (
      <div className="file-card">
        <div className="file-card-head">
          <span className="file-badge">
            <Icon name="file" size={18} />
          </span>
          <div className="file-card-text">
            <strong title={workspace.source_filename}>{workspace.source_filename}</strong>
            <span>
              {workspace.tables.length} {workspace.tables.length === 1 ? "table" : "tables"} loaded
            </span>
          </div>
        </div>
        <div className="file-card-actions">
          <button type="button" className="rail-btn" disabled={uploading} onClick={() => inputRef.current?.click()}>
            <Icon name="refresh" size={15} /> {uploading ? "Loading..." : "Replace"}
          </button>
          <button type="button" className="rail-btn" onClick={onReset}>
            <Icon name="x" size={15} /> Remove
          </button>
        </div>
        {input}
        {errorEl}
      </div>
    );
  }

  return (
    <div className="uploader">
      <button
        type="button"
        className={`dropzone${dragging ? " dragging" : ""}`}
        disabled={uploading}
        onClick={() => inputRef.current?.click()}
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDragging(false);
          pick(e.dataTransfer.files?.[0]);
        }}
      >
        <span className="dropzone-icon">
          <Icon name="upload" size={26} />
        </span>
        <span className="dropzone-title">{uploading ? "Loading your data..." : "Drop a file here, or click to browse"}</span>
        <span className="dropzone-hint">
          CSV, Excel or SQLite{maxMb ? `, up to ${maxMb} MB` : ""}
        </span>
      </button>
      {input}
      {errorEl}
    </div>
  );
}
