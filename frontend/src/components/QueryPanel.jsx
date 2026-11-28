import { useMemo, useRef, useState } from "react";
import Icon from "./Icons.jsx";

function buildSuggestions(tables) {
  if (!tables?.length) return [];
  const t = tables[0];
  const out = [`How many rows are in ${t.name}?`];
  const num = t.columns.find((c) => /INT|REAL|NUM|FLOA|DOUB|DEC/.test(c.type) && !/(^|_)id$/.test(c.name));
  const cat = t.columns.find((c) => /CHAR|TEXT|CLOB/.test(c.type));
  if (num && cat) out.push(`Show total ${num.name} by ${cat.name}, highest first`);
  if (num) out.push(`What is the average ${num.name}?`);
  if (cat) out.push(`What are the 5 most common values of ${cat.name}?`);
  return out.slice(0, 4);
}

export default function QueryPanel({ loading, onAsk, tables, result, error, history, onViewSql }) {
  const [question, setQuestion] = useState("");
  const inputRef = useRef(null);
  const suggestions = useMemo(() => buildSuggestions(tables), [tables]);

  const submit = () => {
    const q = question.trim();
    if (q && !loading) onAsk(q);
  };

  const fill = (text) => {
    setQuestion(text);
    inputRef.current?.focus();
  };

  return (
    <div className="ask-wrap">
      <div className="composer">
        <textarea
          ref={inputRef}
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              submit();
            }
          }}
          placeholder="Ask anything about your data, e.g. Which region had the highest revenue?"
          rows={2}
          maxLength={1000}
          aria-label="Question about your data"
        />
        <div className="composer-foot">
          <span className="kbd-hint">Enter to ask, Shift+Enter for a new line</span>
          <button type="button" className="send" disabled={loading || !question.trim()} onClick={submit}>
            {loading ? "Thinking..." : "Ask"}
            {!loading && <Icon name="send" size={16} />}
          </button>
        </div>
      </div>

      {!result && !loading && suggestions.length > 0 && (
        <div className="suggest">
          <span className="suggest-label">Try asking</span>
          <div className="chips">
            {suggestions.map((s) => (
              <button key={s} type="button" className="chip" onClick={() => fill(s)}>
                {s}
              </button>
            ))}
          </div>
        </div>
      )}

      {history.length > 0 && (
        <div className="suggest">
          <span className="suggest-label">Recent</span>
          <div className="chips">
            {history.map((h) => (
              <button key={h} type="button" className="chip chip-quiet" onClick={() => fill(h)} title={h}>
                {h.length > 48 ? `${h.slice(0, 47)}…` : h}
              </button>
            ))}
          </div>
        </div>
      )}

      {loading && (
        <div className="card skeleton-card" aria-busy="true" aria-label="Working on your question">
          <div className="skeleton w60" />
          <div className="skeleton w90" />
          <div className="skeleton w40" />
        </div>
      )}

      {error && !loading && (
        <div className="card error-card" role="alert">
          <span className="error-icon">
            <Icon name="alert" size={20} />
          </span>
          <div>
            <p className="error-title">That didn't work</p>
            <p>{error.message}</p>
            {error.sql && (
              <details>
                <summary>See the SQL that failed</summary>
                <pre className="sql">{error.sql}</pre>
              </details>
            )}
          </div>
        </div>
      )}

      {result && !error && !loading && (
        <div className="card answer-card">
          <p className="answer-q">{result.question}</p>
          <p className="answer">{result.answer}</p>
          <div className="stats">
            <span className="stat">{result.row_count.toLocaleString()} {result.row_count === 1 ? "row" : "rows"}</span>
            <span className="stat">{result.columns.length} {result.columns.length === 1 ? "column" : "columns"}</span>
            <span className="stat stat-model">{result.model_used}</span>
            {result.retried && <span className="stat stat-warn">Fixed after one retry</span>}
            <button type="button" className="link-btn" onClick={onViewSql}>
              <Icon name="code" size={15} /> View SQL
            </button>
          </div>
          {result.warnings.map((w) => (
            <p key={w} className="inline-warn">
              <Icon name="alert" size={15} /> {w}
            </p>
          ))}
        </div>
      )}
    </div>
  );
}
