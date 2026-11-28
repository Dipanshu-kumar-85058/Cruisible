import { useCallback, useEffect, useState } from "react";
import { deleteWorkspace, getHealth, getSchema, runQuery, uploadDataset } from "./api/client.js";
import { makeSampleFile } from "./utils/sampleData.js";
import FileUploader from "./components/FileUploader.jsx";
import SchemaViewer from "./components/SchemaViewer.jsx";
import QueryPanel from "./components/QueryPanel.jsx";
import ResultsTable from "./components/ResultsTable.jsx";
import ChartView from "./components/ChartView.jsx";
import Icon from "./components/Icons.jsx";

const STORAGE_KEY = "crucible.workspace";

function remember(id) {
  try {
    if (id) localStorage.setItem(STORAGE_KEY, id);
    else localStorage.removeItem(STORAGE_KEY);
  } catch {
    /* storage unavailable */
  }
}

const TABS = [
  { id: "table", label: "Table", icon: "table" },
  { id: "chart", label: "Chart", icon: "chart" },
  { id: "sql", label: "SQL", icon: "code" },
];

export default function App() {
  const [health, setHealth] = useState(null);
  const [healthError, setHealthError] = useState(false);
  const [workspace, setWorkspace] = useState(null);
  const [uploading, setUploading] = useState(false);
  const [uploadError, setUploadError] = useState("");
  const [asking, setAsking] = useState(false);
  const [result, setResult] = useState(null);
  const [queryError, setQueryError] = useState(null);
  const [runId, setRunId] = useState(0);
  const [tab, setTab] = useState("table");
  const [history, setHistory] = useState([]);
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    getHealth().then(setHealth).catch(() => setHealthError(true));
    let saved = null;
    try {
      saved = localStorage.getItem(STORAGE_KEY);
    } catch {
      /* ignore */
    }
    if (saved) getSchema(saved).then(setWorkspace).catch(() => remember(null));
  }, []);

  const handleUpload = useCallback(
    async (file) => {
      setUploading(true);
      setUploadError("");
      try {
        const ws = await uploadDataset(file);
        if (workspace) deleteWorkspace(workspace.workspace_id).catch(() => {});
        setWorkspace(ws);
        remember(ws.workspace_id);
        setResult(null);
        setQueryError(null);
        setHistory([]);
      } catch (err) {
        setUploadError(err.message);
      } finally {
        setUploading(false);
      }
    },
    [workspace]
  );

  const handleReset = useCallback(() => {
    if (workspace) deleteWorkspace(workspace.workspace_id).catch(() => {});
    setWorkspace(null);
    setResult(null);
    setQueryError(null);
    setHistory([]);
    remember(null);
  }, [workspace]);

  const handleAsk = useCallback(
    async (question) => {
      if (!workspace) return;
      setAsking(true);
      setQueryError(null);
      try {
        const res = await runQuery(workspace.workspace_id, question);
        setRunId((n) => n + 1);
        setResult(res);
        setTab("table");
        setHistory((h) => [question, ...h.filter((q) => q !== question)].slice(0, 4));
      } catch (err) {
        setQueryError({ message: err.message, sql: err.sql });
        if (err.status === 404) {
          setWorkspace(null);
          remember(null);
        }
      } finally {
        setAsking(false);
      }
    },
    [workspace]
  );

  const copySql = async () => {
    try {
      await navigator.clipboard.writeText(result.sql);
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch {
      /* clipboard unavailable */
    }
  };

  const status = healthError
    ? { cls: "bad", text: "Backend offline" }
    : !health
    ? { cls: "", text: "Connecting" }
    : !health.gemini_configured
    ? { cls: "warn", text: "API key missing" }
    : { cls: "ok", text: health.primary_model };

  const hasData = result && result.columns.length > 0;

  return (
    <div className="app">
      <aside className="rail">
        <div className="brand">
          <span className="brand-mark" aria-hidden="true" />
          <span className="brand-name">Crucible</span>
        </div>

        <div className="rail-section">
          <h2>Dataset</h2>
          {workspace ? (
            <FileUploader
              variant="compact"
              onUpload={handleUpload}
              onReset={handleReset}
              uploading={uploading}
              error={uploadError}
              maxMb={health?.max_upload_mb}
              workspace={workspace}
            />
          ) : (
            <p className="rail-muted">No dataset loaded yet.</p>
          )}
        </div>

        {workspace && (
          <div className="rail-section">
            <h2>Tables</h2>
            <SchemaViewer key={workspace.workspace_id} tables={workspace.tables} />
          </div>
        )}

        <div className="rail-foot">
          <span className={`status ${status.cls}`}>
            <span className="dot" /> {status.text}
          </span>
        </div>
      </aside>

      <main className="content">
        {!workspace ? (
          <section className="welcome">
            <h1>Ask your data anything.</h1>
            <p className="lede">
              Upload a spreadsheet or database, then ask questions in plain English. Crucible writes the SQL, runs it
              safely in read-only mode, and shows you the answer, the table and a chart.
            </p>
            <FileUploader
              variant="hero"
              onUpload={handleUpload}
              uploading={uploading}
              error={uploadError}
              maxMb={health?.max_upload_mb}
            />
            <div className="or-row">
              <span>No file handy?</span>
              <button type="button" className="ghost-btn" disabled={uploading} onClick={() => handleUpload(makeSampleFile())}>
                <Icon name="sparkle" size={16} /> Try the sample sales data
              </button>
            </div>
            <ul className="points">
              <li>
                <strong>Plain-English questions</strong>
                <span>No SQL needed. Ask the way you would ask a colleague.</span>
              </li>
              <li>
                <strong>Transparent SQL</strong>
                <span>Every answer shows the exact query behind it, and nothing can modify your data.</span>
              </li>
              <li>
                <strong>Tables and charts</strong>
                <span>Sort, search and download results, or switch between bar, line, pie and scatter.</span>
              </li>
            </ul>
          </section>
        ) : (
          <>
            <QueryPanel
              loading={asking}
              onAsk={handleAsk}
              tables={workspace.tables}
              result={result}
              error={queryError}
              history={history}
              onViewSql={() => setTab("sql")}
            />

            {hasData && !asking && (
              <section className="card results-card">
                <div className="tabs" role="tablist">
                  {TABS.map((t) => (
                    <button
                      key={t.id}
                      type="button"
                      role="tab"
                      aria-selected={tab === t.id}
                      className={tab === t.id ? "active" : ""}
                      onClick={() => setTab(t.id)}
                    >
                      <Icon name={t.icon} size={16} /> {t.label}
                    </button>
                  ))}
                </div>
                <div className="tab-panel" hidden={tab !== "table"}>
                  <ResultsTable key={`t${runId}`} columns={result.columns} rows={result.rows} truncated={result.truncated} />
                </div>
                <div className="tab-panel" hidden={tab !== "chart"}>
                  <ChartView key={`c${runId}`} columns={result.columns} rows={result.rows} />
                </div>
                <div className="tab-panel" hidden={tab !== "sql"}>
                  <div className="sql-head">
                    <span>Generated query (read-only SQLite)</span>
                    <button type="button" className="ghost-btn" onClick={copySql}>
                      <Icon name={copied ? "check" : "copy"} size={16} /> {copied ? "Copied" : "Copy"}
                    </button>
                  </div>
                  <pre className="sql">{result.sql}</pre>
                </div>
              </section>
            )}
          </>
        )}
      </main>
    </div>
  );
}
