# Architecture

A modular monolith packaged as a desktop app: a Python engine serves a React interface on a random loopback port, shown in a native window (pywebview). Data lives in SQLite by default; PostgreSQL is supported.

```text
CSV / Hacker News -> validate + deduplicate -> posts -> exact entity matching
  -> model_predictions (baseline labels) -> signals -> FastAPI -> React dashboard
```

| Module (`src/startup_signal/`) | Responsibility |
| --- | --- |
| `models.py`, `migrations/` | Schema |
| `ingestion.py`, `hackernews.py` | Source loading |
| `companies.py` | Registry and alias matching |
| `analysis.py` | Versioned sentiment and intent rules |
| `signals.py` | Robust z-score detector |
| `api.py` | HTTP API and static files |
| `demo.py` | Deterministic synthetic data |
| `desktop.py` | Desktop window and local server |

## Signal method

Distinct contributors per UTC day, with identical texts counted once, compared with the previous 14 days (silent days are zero): `(observed - median) / max(1.4826 * MAD, sqrt(median), 1)`. A signal needs a score of at least 3.5 and at least 5 contributors. Each stores its windows, sample size, detector version, explanation and evidence post IDs.

## Not built yet

Authentication and tenant isolation, audit logs, source permission and retention records, entity review queue, trained models, background scheduling, deployment.
