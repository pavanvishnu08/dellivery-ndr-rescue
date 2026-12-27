"""CLI command to safely sync real sandbox NDR records into the database.

Repeatable and idempotent: re-running skips existing `ndr_id` / `(shipment_id, attempt_no)`
records without duplicating shipments, NDR events, or timeline entries.

Usage (from backend/):
  python -m app.cli.sync_ndrs --status open --max-pages 2 --per-page 50
  python -m app.cli.sync_ndrs --status open --create-tables   # local SQLite bootstrap only
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys

from sqlalchemy.orm import sessionmaker

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.database.session import dispose_database, init_database
from app.integrations.tms_client import DelliveryTMSClient
from app.models import Base
from app.services.ndr_service import NDRService


async def _run_sync(
    *,
    status: str,
    per_page: int,
    max_pages: int | None,
    create_tables: bool,
) -> dict[str, int]:
    settings = get_settings()
    configure_logging(settings.log_level)

    if not settings.database_url:
        raise SystemExit("ERROR: DATABASE_URL is not set.")
    if settings.tms_api_key is None or not settings.tms_api_key.get_secret_value().strip():
        raise SystemExit("ERROR: TMS_API_KEY is not set.")

    engine = init_database(settings)
    assert engine is not None
    if create_tables:
        Base.metadata.create_all(engine)

    db = sessionmaker(bind=engine, expire_on_commit=False)()
    try:
        salt = settings.pii_hash_salt.get_secret_value() if settings.pii_hash_salt else None
        async with DelliveryTMSClient.from_settings(settings) as client:
            summary = await NDRService(db, client, pii_hash_salt=salt).sync_ndr_feed(
                status=status,  # type: ignore[arg-type]
                per_page=per_page,
                max_pages=max_pages,
            )
        return {
            "pages_fetched": summary.pages_fetched,
            "events_fetched": summary.events_fetched,
            "events_inserted": summary.events_inserted,
            "duplicates_skipped": summary.duplicates_skipped,
        }
    finally:
        db.close()
        dispose_database()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Idempotently sync Dellivery TMS NDR events into the database."
    )
    parser.add_argument("--status", choices=["open", "closed"], default="open")
    parser.add_argument("--per-page", type=int, default=50)
    parser.add_argument("--max-pages", type=int, default=None)
    parser.add_argument(
        "--create-tables",
        action="store_true",
        help="Create SQLAlchemy tables if missing (for local SQLite only; use Alembic on Postgres).",
    )
    args = parser.parse_args()

    result = asyncio.run(
        _run_sync(
            status=args.status,
            per_page=args.per_page,
            max_pages=args.max_pages,
            create_tables=args.create_tables,
        )
    )
    print(json.dumps(result, indent=2))
    sys.exit(0)


if __name__ == "__main__":
    main()
