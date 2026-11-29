import { FormEvent, StrictMode, useCallback, useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import { Overview, Summary } from "./api";
import { runCommand, View } from "./commands";
import { useApi } from "./ui";
import { CompanyView, CompareView, HelpView, Monitor, NewsView, SignalsView, WatchView } from "./views";
import "./style.css";

const KEYS = [["F1", "GUIDE", "HELP"], ["F2", "MONITOR", "MON"], ["F3", "SIGNALS", "SIG"], ["F4", "COMPARE", "CMP"], ["F5", "WATCHLIST", "WL"], ["F6", "INDIA NEWS", "NEWS"]];

function Clock() {
  const [now, setNow] = useState(new Date());
  useEffect(() => { const id = setInterval(() => setNow(new Date()), 1000); return () => clearInterval(id); }, []);
  return <time>{now.toISOString().slice(11, 19)} UTC</time>;
}

function App() {
  const [view, setView] = useState<View>({ name: "monitor" });
  const [input, setInput] = useState("");
  const [status, setStatus] = useState({ text: "READY. NEW HERE? PRESS F1 OR TYPE HELP.", error: false });
  const [busy, setBusy] = useState(false);
  const [version, setVersion] = useState(0);
  const line = useRef<HTMLInputElement>(null);
  const overview = useApi<Overview>("/overview", version).data;
  const companies = useApi<Summary[]>("/companies", version).data;

  const go = useCallback((next: View) => { setView(next); setStatus({ text: "", error: false }); }, []);

  const execute = useCallback(async (command: string) => {
    if (!companies) return;
    setBusy(true);
    setStatus({ text: command ? `RUNNING ${command.toUpperCase()}…` : "", error: false });
    try {
      const result = await runCommand(command, companies);
      if (result.view) setView(result.view);
      setStatus({ text: result.message, error: false });
      setVersion((v) => v + 1);
      setInput("");
    } catch (error) {
      setStatus({ text: (error as Error).message, error: true });
    } finally {
      setBusy(false);
    }
  }, [companies]);

  useEffect(() => {
    const key = (event: KeyboardEvent) => {
      const shortcut = KEYS.find(([k]) => k === event.key);
      if (shortcut) { event.preventDefault(); if (!busy) execute(shortcut[2]); }
      else if (event.key === "Escape") { setInput(""); go({ name: "monitor" }); }
      else if (event.key === "/" && document.activeElement !== line.current) { event.preventDefault(); line.current?.focus(); }
    };
    addEventListener("keydown", key);
    return () => removeEventListener("keydown", key);
  }, [execute, go, busy]);

  useEffect(() => { if (!busy) line.current?.focus(); }, [busy, view]);

  const submit = (event: FormEvent) => { event.preventDefault(); if (!busy && input.trim()) execute(input); };
  const common = { version, go };
  const active = { monitor: "MON", signals: "SIG", compare: "CMP", watch: "WL", help: "HELP", news: "NEWS", company: "" }[view.name];

  return (
    <div className="terminal">
      <nav>
        {KEYS.map(([key, label, command]) => (
          <button key={key} disabled={busy} aria-current={active === command ? "page" : undefined} onClick={() => execute(command)}><kbd>{key}</kbd>{label}</button>
        ))}
        <span className="brand">STARTUP SIGNAL TERMINAL</span><Clock />
      </nav>
      <form onSubmit={submit}>
        <span>&gt;</span>
        <input ref={line} autoFocus aria-label="Command line" spellCheck={false} autoComplete="off" autoCapitalize="off"
               placeholder="ENTER COMMAND OR TICKER" value={input} readOnly={busy} onChange={(e) => setInput(e.target.value)} />
        <button type="submit" disabled={busy}>GO</button>
      </form>
      <div className={`status ${status.error ? "down" : ""}`} role="status">{status.text}</div>
      <main>
        {view.name === "monitor" ? (companies ? <Monitor {...common} companies={companies} /> : <p className="empty">LOADING…</p>)
          : view.name === "company" ? <CompanyView key={view.slug} slug={view.slug} {...common} />
          : view.name === "compare" ? <CompareView slugs={view.slugs} {...common} />
          : view.name === "signals" ? <SignalsView {...common} />
          : view.name === "watch" ? <WatchView {...common} />
          : view.name === "news" ? <NewsView topic={view.topic} version={version} />
          : <HelpView />}
      </main>
      <footer>
        {overview?.synthetic && <strong>SYNTHETIC DATA — NOT REAL OBSERVATIONS</strong>}
        <span>{overview?.latest_post_at ? `DATA THRU ${overview.latest_post_at.slice(0, 10)}` : "NO DATA"}</span>
        {overview?.sources["gdelt-news"] && <span>NEWS VIA <a href="https://www.gdeltproject.org/" target="_blank" rel="noreferrer">GDELT PROJECT</a></span>}
        <span>* RULE-BASED ESTIMATE ({overview?.model_version}) · SIGNALS NOT BACKTESTED</span>
      </footer>
    </div>
  );
}

createRoot(document.getElementById("root")!).render(<StrictMode><App /></StrictMode>);
