import { ReactNode, useEffect, useState } from "react";
import { api, Point, Signal } from "./api";

export function useApi<T>(path: string, version = 0) {
  const [state, setState] = useState<{ path?: string; data?: T; error?: string }>({});
  useEffect(() => {
    let live = true;
    api<T>(path)
      .then((data) => live && setState({ path, data }))
      .catch((error: Error) => live && setState({ path, error: error.message }));
    return () => { live = false; };
  }, [path, version]);
  return state.path === path ? state : {};  // never show another view's data
}

export function Load<T>({ state, children }: { state: { data?: T; error?: string }; children: (data: T) => ReactNode }) {
  if (state.error) return <p className="empty down">ERROR: {state.error}</p>;
  return state.data ? <>{children(state.data)}</> : <p className="empty">LOADING…</p>;
}

export const Panel = ({ title, note, className = "", children }:
  { title: string; note?: string; className?: string; children: ReactNode }) => (
  <section className={`panel ${className}`}>
    <header><h2>{title}</h2>{note && <span>{note}</span>}</header>
    <div className="body">{children}</div>
  </section>
);

export const words = (value: string) => value.replace(/_/g, " ").toUpperCase();

export const Change = ({ value }: { value: number | null }) =>
  value === null ? <span className="dim">N/A</span>
    : <span className={value > 0 ? "up" : value < 0 ? "down" : "dim"}>{value > 0 ? "▲" : value < 0 ? "▼" : ""}{Math.abs(value)}%</span>;

export function Spark({ series }: { series: Point[] }) {
  const max = Math.max(1, ...series.map((p) => p.mentions));
  const points = series.map((p, i) => `${(i / Math.max(1, series.length - 1)) * 90},${15 - (p.mentions / max) * 14}`);
  return <svg width="90" height="16" role="img" aria-label="30 day mention trend"><polyline points={points.join(" ")} /></svg>;
}

export function Chart({ series }: { series: Point[] }) {
  if (!series.length) return <p className="empty">NO POSTS YET. Try FETCH.</p>;
  const max = Math.max(1, ...series.map((p) => p.mentions));
  return (
    <div className="chart">
      <div className="axis">{[max, Math.round(max / 2), 0].map((v, i) => <span key={i}>{v}</span>)}</div>
      <div className="bars">
        {series.map((p) => (
          <div key={p.date} title={`${p.date}: ${p.mentions} mentions, ${p.authors} contributors`}>
            <i style={{ height: `${(p.mentions / max) * 100}%` }} />
          </div>
        ))}
      </div>
      <div className="dates"><span>{series[0].date}</span><span>{series[series.length - 1].date}</span></div>
    </div>
  );
}

export function Distribution({ counts }: { counts: Record<string, number> }) {
  const rows = Object.entries(counts).sort((a, b) => b[1] - a[1]);
  const total = rows.reduce((sum, [, n]) => sum + n, 0);
  if (!total) return <p className="empty">NO DATA</p>;
  return (
    <table><tbody>
      {rows.map(([label, n]) => (
        <tr key={label}><td>{words(label)}</td><td className="wide"><b style={{ width: `${(100 * n) / total}%` }} /></td><td className="num">{n}</td></tr>
      ))}
    </tbody></table>
  );
}

export function Signals({ signals, open, compact = false }:
  { signals: Signal[]; open: (slug: string) => void; compact?: boolean }) {
  if (!signals.length) return <p className="empty">NO SIGNALS ABOVE THRESHOLD</p>;
  return (
    <table>
      <thead><tr><th>DATE</th><th>TICKER</th><th>SIGNAL</th><th>SEV</th><th className="num">Z / SCORE</th><th className="num">N</th>
        {!compact && <><th>CONF</th><th>EXPLANATION</th></>}</tr></thead>
      <tbody>
        {signals.map((s) => (
          <tr key={s.id} className="link" title={s.explanation} onClick={() => open(s.slug)}>
            <td>{s.observed_on.slice(5)}</td>
            <td><button className="ticker" onClick={() => open(s.slug)}>{s.slug.toUpperCase()}</button></td>
            <td>{words(s.signal_type)}</td>
            <td><span className={`sev ${s.severity}`}>{s.severity === "medium" ? "MED" : s.severity.toUpperCase()}</span></td>
            <td className="num">{s.score.toFixed(1)}</td>
            <td className="num">{s.sample_size}</td>
            {!compact && <><td>{s.confidence.toUpperCase()}</td><td className="why">{s.explanation}</td></>}
          </tr>
        ))}
      </tbody>
    </table>
  );
}
