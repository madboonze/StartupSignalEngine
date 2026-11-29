import { useEffect, useState } from "react";
import { Article, Profile, Signal, Summary, Watch } from "./api";
import { GUIDE, View } from "./commands";
import { Change, Chart, Distribution, Load, Panel, Signals, Spark, useApi, words } from "./ui";

type Common = { version: number; go: (view: View) => void };
const openWith = (go: Common["go"]) => (slug: string) => go({ name: "company", slug });

export function Monitor({ version, go, companies }: Common & { companies: Summary[] }) {
  const [index, setIndex] = useState(0);
  const selected = companies[Math.min(index, companies.length - 1)];
  const signals = useApi<Signal[]>("/signals", version);

  useEffect(() => {
    const key = (event: KeyboardEvent) => {
      const typed = (document.activeElement as HTMLInputElement | null)?.value;
      if (event.key === "ArrowDown" || event.key === "ArrowUp") {
        event.preventDefault();
        setIndex((i) => Math.max(0, Math.min(companies.length - 1, i + (event.key === "ArrowDown" ? 1 : -1))));
      } else if (event.key === "Enter" && !typed && selected && (event.target as HTMLElement).tagName !== "BUTTON") {
        go({ name: "company", slug: selected.slug });
      }
    };
    addEventListener("keydown", key);
    return () => removeEventListener("keydown", key);
  }, [companies, selected, go]);

  if (!selected) return <HelpView />;

  return (
    <div className="monitor">
      <Panel title="1) MARKET MONITOR" note="30D · ↑↓ SELECT · ENTER OPEN" className="wide-panel">
        <table>
          <thead><tr><th>TICKER</th><th>NAME</th><th>SECTOR</th><th>TREND</th><th className="num">MENT</th><th className="num">CONTRIB</th><th className="num">7D</th><th className="num">7D CHG</th><th className="num">POS%*</th><th className="num">BUY INT*</th><th className="num">DEV*</th><th className="num">SIG</th></tr></thead>
          <tbody>{companies.map((c, i) => (
            <tr key={c.slug} className={`link ${c === selected ? "selected" : ""}`} aria-selected={c === selected}
                onMouseEnter={() => setIndex(i)} onClick={() => go({ name: "company", slug: c.slug })}>
              <td><button className="ticker" onClick={() => go({ name: "company", slug: c.slug })}>{c.slug.toUpperCase()}</button></td>
              <td>{c.name}</td><td className="dim">{c.sector ?? "-"}</td><td><Spark series={c.series} /></td>
              <td className="num">{c.mentions}</td><td className="num">{c.contributors}</td><td className="num">{c.mentions_7d}</td>
              <td className="num"><Change value={c.change_7d_pct} /></td>
              <td className="num">{c.positive_pct ?? "-"}</td><td className="num">{c.purchase_intent}</td>
              <td className="num">{c.developer_interest}</td><td className="num">{c.signal_count}</td>
            </tr>
          ))}</tbody>
        </table>
      </Panel>
      <Panel title={`2) ${selected.slug.toUpperCase()} · DAILY MENTIONS`} note="OBSERVED">
        <Chart series={selected.series} />
      </Panel>
      <Panel title="3) SIGNAL TAPE" note="NEWEST FIRST">
        <Load state={signals}>{(rows) => <Signals signals={rows.slice(0, 30)} open={openWith(go)} compact />}</Load>
      </Panel>
    </div>
  );
}

export function SignalsView({ version, go }: Common) {
  const signals = useApi<Signal[]>("/signals", version);
  return (
    <Panel title="SIGNAL MONITOR" note="RESEARCH LEADS, NOT INVESTMENT ADVICE" className="full">
      <Load state={signals}>{(rows) => <Signals signals={rows} open={openWith(go)} />}</Load>
    </Panel>
  );
}

export function CompanyView({ slug, version, go }: Common & { slug: string }) {
  const profile = useApi<Profile>(`/companies/${slug}`, version);
  return (
    <Load state={profile}>{(c) => (
      <div className="company">
        <div className="quote">
          <h1>{c.slug.toUpperCase()}</h1><span>{c.name}</span><span className="dim">{c.sector} {c.website && `· ${c.website}`} · MATCHES: {!c.match_rule ? "WEBSITE ONLY" : c.match_rule === "name" ? "NAME OR WEBSITE" : `NAME + (${c.match_rule})`}</span>
          <dl>
            {([["MENT 30D", c.mentions], ["CONTRIB", c.contributors], ["LAST 7D", c.mentions_7d],
               ["BUY INTENT*", c.purchase_intent], ["DEV INT*", c.developer_interest]] as const)
              .map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}
            <div><dt>7D CHG</dt><dd><Change value={c.change_7d_pct} /></dd></div>
          </dl>
        </div>
        <Panel title="1) DAILY MENTIONS" note="OBSERVED · UTC" className="wide-panel"><Chart series={c.series} /></Panel>
        <Panel title="2) SENTIMENT*"><Distribution counts={c.sentiment} /></Panel>
        <Panel title="3) USER INTENT*"><Distribution counts={c.intent} /></Panel>
        <Panel title="4) SOURCES" note={`ALIASES: ${c.aliases.join(", ")}`}><Distribution counts={c.sources} /></Panel>
        <Panel title="5) SIGNALS" className="wide-panel"><Signals signals={c.signals} open={openWith(go)} /></Panel>
        <Panel title="6) LATEST POSTS" className="wide-panel">
          {c.recent.length === 0 ? <p className="empty">NO POSTS</p> : (
            <table>
              <thead><tr><th>DATE</th><th>SOURCE</th><th>TEXT</th><th>SENT*</th><th>INTENT*</th></tr></thead>
              <tbody>{c.recent.map((p) => (
                <tr key={p.id}>
                  <td>{p.published_at.slice(5, 10)}</td><td className="dim">{p.url?.startsWith("https://") ? <a href={p.url} target="_blank" rel="noreferrer">{p.source} ↗</a> : p.source}</td>
                  <td className="why">{p.text.length > 280 ? `${p.text.slice(0, 280)}…` : p.text}</td>
                  <td>{p.sentiment?.toUpperCase()}</td><td>{p.intent && words(p.intent)}</td>
                </tr>
              ))}</tbody>
            </table>
          )}
        </Panel>
      </div>
    )}</Load>
  );
}

export function CompareView({ slugs, version, go }: Common & { slugs: string[] }) {
  const data = useApi<Summary[]>(`/compare?${slugs.map((s) => `slugs=${s}`).join("&")}`, version);
  const rows: [string, (c: Summary) => React.ReactNode][] = [
    ["TREND", (c) => <Spark series={c.series} />], ["MENTIONS 30D", (c) => c.mentions],
    ["CONTRIBUTORS", (c) => c.contributors], ["LAST 7D", (c) => c.mentions_7d],
    ["7D CHANGE", (c) => <Change value={c.change_7d_pct} />], ["POSITIVE %*", (c) => c.positive_pct ?? "-"],
    ["BUY INTENT*", (c) => c.purchase_intent], ["DEV INTEREST*", (c) => c.developer_interest],
    ["SOURCES", (c) => Object.keys(c.sources).length], ["SIGNALS", (c) => c.signal_count],
  ];
  return (
    <Panel title="COMPARISON" note="CMP <T1> <T2> [T3] [T4]" className="full">
      <Load state={data}>{(companies) => (
        <table className="compare">
          <thead><tr><th>METRIC</th>{companies.map((c) => <th key={c.slug}><button className="ticker" onClick={() => go({ name: "company", slug: c.slug })}>{c.slug.toUpperCase()}</button></th>)}</tr></thead>
          <tbody>{rows.map(([label, cell]) => <tr key={label}><td className="dim">{label}</td>{companies.map((c) => <td key={c.slug}>{cell(c)}</td>)}</tr>)}</tbody>
        </table>
      )}</Load>
    </Panel>
  );
}

export function WatchView({ version, go }: Common) {
  const list = useApi<Watch[]>("/watchlist", version);
  return (
    <Load state={list}>{(entries) => entries.length === 0
      ? <Panel title="WATCHLIST" className="full"><p className="empty">EMPTY. Type <em>WATCH &lt;ticker&gt;</em>.</p></Panel>
      : <div className="stack">{entries.map((w) => (
          <Panel key={w.slug} title={`${w.slug.toUpperCase()} · ${w.alerts.length} ALERT(S) ≥ ${w.alert_min_severity.toUpperCase()}`} note={`NOTE ${w.slug.toUpperCase()} <text>`}>
            <p className="note">{w.note || <span className="dim">No note.</span>}</p>
            <Signals signals={w.alerts} open={openWith(go)} />
          </Panel>
        ))}</div>}</Load>
  );
}

export function HelpView() {
  return (
    <Panel title="GUIDE · START HERE" note="TYPE IN THE TOP LINE, PRESS ENTER" className="full">
      <div className="intro">
        <p>A <em>ticker</em> is the company name without spaces or punctuation: "Example Co" is <em>exampleco</em>.</p>
        <p><em>Practise:</em> DEMO → quillbyte → SIG → CLEARDEMO</p>
        <p><em>Track a real company:</em> NEWS → ADD → MATCH → FETCH → open its ticker → check the posts → NOTE</p>
        <p className="dim">/ jumps to the command line · ESC returns to the monitor · ↑↓ and ENTER open a company · nothing refreshes automatically</p>
      </div>
      <table>
        <thead><tr><th>COMMAND</th><th>WHAT IT DOES</th><th>EXAMPLE</th></tr></thead>
        <tbody>{GUIDE.flatMap(([group, rows]) => [
          <tr key={group}><th className="group" colSpan={3}>{group}</th></tr>,
          ...rows.map(([command, text, example]) => (
            <tr key={command}><td className="amber">{command}</td><td className="why">{text}</td><td className="dim">{example}</td></tr>
          )),
        ])}</tbody>
      </table>
    </Panel>
  );
}

export function NewsView({ topic, version }: { topic: string; version: number }) {
  const news = useApi<Article[]>(`/discover?q=${encodeURIComponent(topic)}`, version);
  return (
    <Panel title={`INDIA STARTUP NEWS${topic ? ` · ${topic.toUpperCase()}` : ""}`} note="LAST 14 DAYS · NOT STORED" className="full">
      <p className="note">Headlines via the <a href="https://www.gdeltproject.org/" target="_blank" rel="noreferrer">GDELT Project</a>. See a company worth following? Type <em>ADD &lt;name&gt;</em>.</p>
      <Load state={news}>{(articles) => articles.length === 0 ? <p className="empty">NO HEADLINES FOUND</p> : (
        <table>
          <thead><tr><th>DATE</th><th>HEADLINE</th><th>PUBLISHER</th></tr></thead>
          <tbody>{articles.map((a) => (
            <tr key={a.url}>
              <td>{a.published_at.slice(5, 10)}</td>
              <td className="why">{/^https?:\/\//.test(a.url) ? <a href={a.url} target="_blank" rel="noreferrer">{a.title}</a> : a.title}</td>
              <td className="dim">{a.publisher}</td>
            </tr>
          ))}</tbody>
        </table>
      )}</Load>
    </Panel>
  );
}
