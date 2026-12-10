"""Administrator maintenance CLI. Preview first, then pass --apply to delete."""
import argparse
from datetime import datetime, timedelta, timezone
from sqlalchemy import select
from app.config import settings
from app.db.session import SessionLocal
from app.db.models import CandidateModel


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    scope = parser.add_mutually_exclusive_group(required=True)
    scope.add_argument("--candidate-id")
    scope.add_argument("--older-than-days", type=int)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    if args.older_than_days is not None and args.older_than_days < 1:
        parser.error("Retention must be at least one day.")
    with SessionLocal.begin() as db:
        query = select(CandidateModel)
        if args.candidate_id:
            query = query.where(CandidateModel.id == args.candidate_id)
        else:
            cutoff = datetime.now(timezone.utc) - timedelta(days=args.older_than_days)
            query = query.where(CandidateModel.created_at < cutoff)
        records = db.scalars(query).all()
        if args.apply:
            for record in records:
                db.delete(record)
        print(f"{len(records)} candidate records selected; apply={args.apply}")


if __name__ == "__main__":
    main()
