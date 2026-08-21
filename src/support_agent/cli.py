from __future__ import annotations

import argparse
import json
from pathlib import Path

from .database import BusinessStore
from .model_client import RuleBasedModelClient
from .workflow import SupportWorkflow


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run the support multi-agent demo")
    parser.add_argument("--db", default="support_agent.db", help="SQLite database path")
    subparsers = parser.add_subparsers(dest="command", required=True)

    run_parser = subparsers.add_parser("run", help="start a new support ticket")
    run_parser.add_argument("--ticket", required=True)
    run_parser.add_argument("--order")
    run_parser.add_argument("--message", required=True)

    resume_parser = subparsers.add_parser("resume", help="resume a saved ticket")
    resume_parser.add_argument("--ticket", required=True)
    decision = resume_parser.add_mutually_exclusive_group()
    decision.add_argument("--approve", action="store_true")
    decision.add_argument("--reject", action="store_true")
    return parser


def main() -> None:
    args = build_parser().parse_args()
    store = BusinessStore.from_sqlite_path(Path(args.db))
    store.initialize()
    store.seed_demo_data()
    workflow = SupportWorkflow(store, RuleBasedModelClient())

    if args.command == "run":
        state = workflow.start(
            ticket_id=args.ticket,
            message=args.message,
            order_id=args.order,
        )
    else:
        approved = True if args.approve else False if args.reject else None
        state = workflow.resume(args.ticket, approved=approved)
    print(json.dumps(state.to_dict(), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
