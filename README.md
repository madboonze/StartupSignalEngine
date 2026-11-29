# Startup Signal Terminal

A desktop terminal for spotting unusual changes in how people talk about startups. It runs on your own computer with a built-in database. This is an early MVP.

![Market monitor](docs/screenshots/monitor.png)

> Screenshots show **synthetic data about fictional companies**, not real market observations.

## Features

- Native window, keyboard-driven: command line, function keys, arrow-key selection
- Market monitor, signal tape, company pages, comparison, watchlist with notes and alerts
- Hacker News connector and CSV import with duplicate prevention
- Conservative entity matching: ambiguous mentions are never assigned
- Baseline sentiment and intent rules; interpretable surge and duplicate-text signals
- Built-in SQLite database; PostgreSQL optional for development

![Company page](docs/screenshots/company.png)

![Built-in guide](docs/screenshots/guide.png)

## Build the app (macOS)

Needs Python 3.10+ and Node 20.19+ to build. The finished app needs neither, and no Docker.

```bash
./scripts/build_app.sh
open "dist/Startup Signal Terminal.app"
```

The app is not code-signed or notarized, so macOS on another computer will block it until the user explicitly allows it.

## Commands

| Command | Action |
| --- | --- |
| `DEMO` / `CLEARDEMO` | Load or remove synthetic data |
| `ADD <name> [domain]` | Track a company |
| `NEWS [topic]` | Recent Indian startup headlines |
| `FETCH <ticker> [days]` | Pull Hacker News posts and Indian news headlines |
| `SITE <ticker> <domain>` | Set the company website |
| `MATCH <ticker> DOMAIN / NAME / words` | Choose what counts as a mention |
| `REMOVE <ticker>` | Delete a company and its posts |
| `<ticker>` | Open a company |
| `CMP <t1> <t2>` | Compare 2 to 4 companies |
| `WATCH`, `UNWATCH`, `NOTE <ticker> <text>` | Watchlist |
| `MON`, `SIG`, `WL`, `HELP` | Switch screens (F2, F3, F5, F1) |

`/` focuses the command line and Esc returns to the monitor. On Mac keyboards, function keys may need Fn.

The app stores data in `~/Library/Application Support/StartupSignalTerminal/` (macOS).

## Development

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev,desktop]"
(cd web && npm ci && npm run build)
startup-signal-terminal
```

To use PostgreSQL with the command-line tools, copy `.env.example` to `.env` and run `docker compose up -d --wait`. The desktop app ignores `.env`; set `SST_DATABASE_URL` to point it elsewhere.

## Real data from Hacker News

In the app (run `CLEARDEMO` first if demo data is loaded):

```text
ADD Example Co example.com
FETCH exampleco 30
```

By default only posts containing the company's website are counted. Use `MATCH` to also accept the name, either alone or beside chosen words.

Reddit is not supported: Reddit stopped accepting new public API access requests after 31 October 2026. LinkedIn is not supported: its API does not offer search for mentions of other companies.

The connector uses the [HN Search API](https://hn.algolia.com/api). It has been tested against a simulated API, not yet against the live service. Check the provider's terms before commercial use or redistributing data.

## Indian news

`NEWS` and `FETCH` use the [GDELT Project](https://www.gdeltproject.org/) DOC API, which needs no key. GDELT permits commercial use with a citation and link. Only English-language headlines from India-based publishers are searched, for about the last three months. Headlines are stored only when they name the company and `MATCH` allows it. Articles belong to their publishers. For news, a "contributor" is a publisher. This connector has been tested against a simulated API, not the live service.

## CSV import

```bash
startup-signal seed-companies
startup-signal ingest --file data/sample_posts.csv
startup-signal analyze
```

Required columns: `source, source_post_id, author_id, text, published_at, company_mention`. Timestamps need a timezone. The sample file is synthetic.

## Tests

`pytest` runs against a temporary SQLite database. For PostgreSQL, set `TEST_DATABASE_URL` to a database whose name ends in `_test`. The frontend is type-checked by `npm run build`.

## Limitations

- **Early MVP.** Single user, no authentication or organizations. The app uses a loopback-only local server.
- Sentiment and intent come from keyword rules, not a trained model, with no measured accuracy.
- Signal thresholds are hand-chosen and not backtested. No seasonality adjustment.
- Entity matching is exact text only. Context words reduce false matches but do not eliminate them.
- Two source connectors, neither yet verified against the live service; no scheduler or external alert delivery.
- No frontend unit tests.

Signals are research leads, not investment advice.

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md). No open-source license has been chosen yet.
Try it (Apple-silicon Macs)
Download StartupSignalTerminal-mac.zip from the latest release and unzip it.
Open Startup Signal Terminal.
This is an unnotarized student project, so macOS may block it. If you're comfortable running it, go to System Settings → Privacy & Security and choose Open Anyway.
Type DEMO and press Enter, then try quillbyte, SIG and HELP.

