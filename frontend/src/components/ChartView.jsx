import { useMemo, useState } from "react";
import {
  Bar, BarChart, CartesianGrid, Cell, Legend, Line, LineChart, Pie, PieChart,
  ResponsiveContainer, Scatter, ScatterChart, Tooltip, XAxis, YAxis,
} from "recharts";

const COLORS = ["#2556E8", "#F2A93B", "#1FA38A", "#C0508A", "#7A5AF8", "#E4572E", "#3AA0D8", "#8DA13A", "#6B7A90", "#B88A2B"];
const TYPES = [
  { id: "bar", label: "Bar" },
  { id: "line", label: "Line" },
  { id: "pie", label: "Pie" },
  { id: "doughnut", label: "Doughnut" },
  { id: "scatter", label: "Scatter" },
];
const MAX_POINTS = 60;

const tick = { fill: "var(--muted)", fontSize: 12 };
const grid = { stroke: "var(--border)", strokeDasharray: "3 3" };
const tooltipStyle = {
  contentStyle: {
    background: "var(--panel)",
    border: "1px solid var(--border)",
    borderRadius: 8,
    color: "var(--text)",
    fontSize: 13,
    boxShadow: "0 6px 20px rgba(0,0,0,0.12)",
  },
  itemStyle: { color: "var(--text)" },
  labelStyle: { color: "var(--muted)", marginBottom: 2 },
};

function toNumber(v) {
  if (typeof v === "number") return Number.isFinite(v) ? v : null;
  if (typeof v === "string" && v.trim() !== "") {
    const n = Number(v.replace(/,/g, ""));
    return Number.isFinite(n) ? n : null;
  }
  return null;
}

function numericColumns(columns, rows) {
  return columns.filter((_, i) => {
    let total = 0;
    let nums = 0;
    for (const r of rows) {
      const v = r[i];
      if (v === null || v === undefined || v === "") continue;
      total += 1;
      if (toNumber(v) !== null) nums += 1;
    }
    return total > 0 && nums / total >= 0.9;
  });
}

function inferDefaults(columns, rows) {
  const numeric = numericColumns(columns, rows);
  const categorical = columns.filter((c) => !numeric.includes(c));
  const x = categorical[0] ?? columns[0];
  const y = numeric.find((c) => c !== x) ?? numeric[0] ?? "";
  const type = /date|month|year|week|day|quarter|time/i.test(x) ? "line" : "bar";
  return { x, y, type };
}

const short = (s) => (String(s).length > 14 ? `${String(s).slice(0, 13)}…` : String(s));

export default function ChartView({ columns, rows }) {
  const numeric = useMemo(() => numericColumns(columns, rows), [columns, rows]);
  const defaults = useMemo(() => inferDefaults(columns, rows), [columns, rows]);
  const [type, setType] = useState(defaults.type);
  const [x, setX] = useState(defaults.x);
  const [y, setY] = useState(defaults.y);

  if (numeric.length === 0 || rows.length === 0) {
    return (
      <div className="empty-state">
        <p className="empty-title">Nothing to chart yet</p>
        <p>This result has no numeric column. Try a question that asks for a count, sum or average.</p>
      </div>
    );
  }

  const canScatter = numeric.length >= 2;
  const xOptions = type === "scatter" ? numeric : columns;

  const changeType = (next) => {
    setType(next);
    if (next === "scatter") {
      const nx = numeric.includes(x) ? x : numeric[0];
      const ny = numeric.includes(y) && y !== nx ? y : numeric.find((c) => c !== nx);
      setX(nx);
      setY(ny);
    }
  };

  const xi = columns.indexOf(x);
  const yi = columns.indexOf(y);
  const points = rows
    .map((r) => ({
      label: r[xi] === null || r[xi] === undefined ? "(null)" : String(r[xi]),
      xnum: toNumber(r[xi]),
      value: toNumber(r[yi]),
    }))
    .filter((p) => p.value !== null);

  let content;
  let note = "";

  if (type === "scatter") {
    const data = points.filter((p) => p.xnum !== null).map((p) => ({ x: p.xnum, y: p.value }));
    content = (
      <ResponsiveContainer width="100%" height={360}>
        <ScatterChart margin={{ top: 10, right: 20, bottom: 24, left: 0 }}>
          <CartesianGrid {...grid} />
          <XAxis type="number" dataKey="x" name={x} tick={tick} stroke="var(--border)" label={{ value: x, position: "insideBottom", offset: -12, fill: "var(--muted)", fontSize: 12 }} />
          <YAxis type="number" dataKey="y" name={y} tick={tick} stroke="var(--border)" />
          <Tooltip cursor={{ strokeDasharray: "3 3" }} {...tooltipStyle} />
          <Scatter data={data} fill={COLORS[0]} fillOpacity={0.75} />
        </ScatterChart>
      </ResponsiveContainer>
    );
  } else if (type === "pie" || type === "doughnut") {
    const positive = points.filter((p) => p.value > 0).sort((a, b) => b.value - a.value);
    const top = positive.slice(0, 10);
    const rest = positive.slice(10).reduce((sum, p) => sum + p.value, 0);
    const data = rest > 0 ? [...top, { label: "Other", value: rest }] : top;
    if (positive.length > 10) note = "Showing the 10 largest slices; the rest are grouped as Other.";
    if (data.length === 0) note = "Pie charts need positive values.";
    content = (
      <ResponsiveContainer width="100%" height={360}>
        <PieChart>
          <Pie
            data={data}
            dataKey="value"
            nameKey="label"
            innerRadius={type === "doughnut" ? 80 : 0}
            outerRadius={130}
            paddingAngle={type === "doughnut" ? 2 : 0}
            stroke="var(--panel)"
          >
            {data.map((_, i) => (
              <Cell key={i} fill={COLORS[i % COLORS.length]} />
            ))}
          </Pie>
          <Tooltip {...tooltipStyle} />
          <Legend wrapperStyle={{ color: "var(--muted)", fontSize: 13 }} />
        </PieChart>
      </ResponsiveContainer>
    );
  } else {
    const data = points.slice(0, MAX_POINTS);
    if (points.length > MAX_POINTS) note = `Showing the first ${MAX_POINTS} of ${points.length} rows.`;
    const axes = (
      <>
        <CartesianGrid {...grid} vertical={false} />
        <XAxis dataKey="label" tickFormatter={short} tick={tick} stroke="var(--border)" angle={-30} textAnchor="end" height={70} interval="preserveStartEnd" />
        <YAxis tick={tick} stroke="var(--border)" width={64} />
        <Tooltip cursor={{ fill: "var(--accent-soft)" }} {...tooltipStyle} />
      </>
    );
    content =
      type === "line" ? (
        <ResponsiveContainer width="100%" height={360}>
          <LineChart data={data} margin={{ top: 10, right: 20, bottom: 10, left: 0 }}>
            {axes}
            <Line type="monotone" dataKey="value" name={y} stroke={COLORS[0]} strokeWidth={2.5} dot={data.length <= 40} activeDot={{ r: 5 }} />
          </LineChart>
        </ResponsiveContainer>
      ) : (
        <ResponsiveContainer width="100%" height={360}>
          <BarChart data={data} margin={{ top: 10, right: 20, bottom: 10, left: 0 }}>
            {axes}
            <Bar dataKey="value" name={y} fill={COLORS[0]} radius={[4, 4, 0, 0]} maxBarSize={56} />
          </BarChart>
        </ResponsiveContainer>
      );
  }

  return (
    <div className="chart">
      <div className="chart-controls">
        <div className="seg" role="group" aria-label="Chart type">
          {TYPES.map((t) => (
            <button
              key={t.id}
              type="button"
              className={type === t.id ? "active" : ""}
              aria-pressed={type === t.id}
              disabled={t.id === "scatter" && !canScatter}
              onClick={() => changeType(t.id)}
              title={t.id === "scatter" && !canScatter ? "Scatter needs two numeric columns" : undefined}
            >
              {t.label}
            </button>
          ))}
        </div>
        <label className="select-field">
          <span>{type === "scatter" ? "X axis" : "Label"}</span>
          <select value={x} onChange={(e) => setX(e.target.value)}>
            {xOptions.map((c) => (
              <option key={c} value={c}>{c}</option>
            ))}
          </select>
        </label>
        <label className="select-field">
          <span>{type === "pie" || type === "doughnut" ? "Value" : "Y axis"}</span>
          <select value={y} onChange={(e) => setY(e.target.value)}>
            {numeric.map((c) => (
              <option key={c} value={c}>{c}</option>
            ))}
          </select>
        </label>
      </div>
      {content}
      {note && <p className="chart-note">{note}</p>}
    </div>
  );
}
