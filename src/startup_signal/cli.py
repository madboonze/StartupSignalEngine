import argparse
import logging
import sys

from sqlalchemy.exc import OperationalError, ProgrammingError

from .analysis import analyze_posts
from .companies import add_company
from .db import make_engine, make_session, upgrade_database
from .demo import seed_demo
from .hackernews import ingest_hackernews
from .ingestion import ingest_csv
from .metrics import get_daily_metrics, rebuild_daily_metrics, simple_spike_alerts
from .signals import detect_signals

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")


def run(args: argparse.Namespace) -> None:
    engine = make_engine()
    target = engine.url.render_as_string(hide_password=True)

    if args.command == "init-db":
        upgrade_database()
        print(f"Database migrated: {target}")
        return
    if args.command == "serve":
        import uvicorn
        uvicorn.run("startup_signal.api:app", host="127.0.0.1", port=args.port)
        return

    # One transaction per command: commits on success, rolls back on any error.
    with make_session(engine) as session, session.begin():
        if args.command == "check-db":
            session.connection()
            print(f"Connected: {target}")
        elif args.command == "seed-companies":
            add_company(session, "novaai", "NovaAI",
                        ["Nova AI", "novaai.com"], "novaai.com", "AI software")
            add_company(session, "orbitrobotics", "Orbit Robotics",
                        ["Orbit Robotics", "Orbit"], "orbitrobotics.example", "Robotics")
            message = "Demo companies added."
        elif args.command == "seed-demo":
            message = f"Inserted {seed_demo(session)} SYNTHETIC posts for fictional companies."
        elif args.command == "add-company":
            add_company(session, args.slug, args.name, args.alias, args.domain, args.sector)
            message = f"Saved company: {args.slug}"
        elif args.command == "ingest-hn":
            result = ingest_hackernews(session, args.query, args.days)
            message = f"Inserted: {result['inserted']}; duplicates: {result['duplicates']}"
        elif args.command == "analyze":
            count = analyze_posts(session)
            message = f"Analyzed {count} posts. Detected {detect_signals(session)} signals."
        elif args.command == "ingest":
            result = ingest_csv(session, args.file)
            message = (f"Inserted: {result['inserted']}; duplicates: {result['duplicates']}; "
                       f"unmatched company mentions: {result['unmatched']}; "
                       f"ambiguous: {result['ambiguous']}")
        elif args.command == "metrics":
            count = rebuild_daily_metrics(session)
            lines = [f"Built {count} company-day metric rows."]
            for row, name in get_daily_metrics(session):
                lines.append(f"{row.metric_date} | {name} | "
                             f"mentions={row.mention_count} | authors={row.unique_authors} | "
                             f"positive={row.positive_count} | negative={row.negative_count}")
            message = "\n".join(lines)
        elif args.command == "alerts":
            rebuild_daily_metrics(session)
            lines = [
                f"ALERT: {a['company']} on {a['date']} — {a['multiple']}x historical mean "
                f"({a['today_mentions']} vs {a['historical_mean']})"
                for a in simple_spike_alerts(session)
            ]
            message = "\n".join(lines) or "No spike alerts under the current demonstration rule."

    if args.command != "check-db":
        print(message)  # printed only after the commit succeeded


def main():
    parser = argparse.ArgumentParser(prog="startup-signal")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("check-db", help="verify the PostgreSQL connection")
    sub.add_parser("init-db", help="apply database migrations")
    sub.add_parser("seed-companies")
    sub.add_parser("seed-demo", help="load synthetic demonstration data")
    company = sub.add_parser("add-company")
    company.add_argument("--slug", required=True)
    company.add_argument("--name", required=True)
    company.add_argument("--alias", action="append", default=[])
    company.add_argument("--domain", default="")
    company.add_argument("--sector", default="")
    hn = sub.add_parser("ingest-hn", help="fetch Hacker News mentions")
    hn.add_argument("--query", required=True)
    hn.add_argument("--days", type=int, default=30)
    sub.add_parser("analyze", help="label posts and detect signals")
    serve = sub.add_parser("serve", help="run the API and dashboard locally")
    serve.add_argument("--port", type=int, default=8000)
    ingest = sub.add_parser("ingest")
    ingest.add_argument("--file", required=True)
    sub.add_parser("metrics")
    sub.add_parser("alerts")

    try:
        run(parser.parse_args())
    except OperationalError as error:
        sys.exit(f"Cannot use the database: {error.orig}\n"
                 "If you use PostgreSQL, try: docker compose up -d")
    except ProgrammingError as error:
        sys.exit(f"Database error: {error.orig}\n"
                 "If a table is missing, run: startup-signal init-db")
    except (RuntimeError, ValueError, FileNotFoundError) as error:
        sys.exit(f"Error: {error}")


if __name__ == "__main__":
    main()
