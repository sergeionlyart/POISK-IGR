"""Local command-line workflow for ingestion, QA, and export."""

from __future__ import annotations

import argparse
import json
from collections.abc import Sequence
from pathlib import Path

from pydantic import TypeAdapter

from .agents_runtime import (
    build_responses_multi_agent_request,
    load_agent_pipeline,
)
from .bundle_merge import merge_registry_bundles
from .candidate_ingest import ingest_candidate_file
from .contact_ingest import contact_batch_to_bundle, load_contact_batch
from .contact_review import reviewed_contact_file_to_bundle
from .database import RegistryDatabase
from .exporter import export_database
from .game_ingest import game_batch_to_bundle, load_game_batch
from .game_review import reviewed_game_file_to_bundle
from .models import RegistryBundle
from .people_ingest import load_people_batch, people_batch_to_bundle
from .people_relation_review import reviewed_people_relations_file_to_bundle
from .people_review import reviewed_people_file_to_bundle
from .qa import ManualReview, audit_bundle
from .rereview import apply_independent_review, load_independent_review
from .review import count_promoted_claims, reviewed_candidate_file_to_bundle
from .trace import TraceWriter, verify_trace

_MANUAL_REVIEW_ADAPTER = TypeAdapter(tuple[ManualReview, ...])


def _json_text(payload: object) -> str:
    return json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True)


def _write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"{_json_text(payload)}\n", encoding="utf-8")


def _database_path(value: str) -> Path:
    path = Path(value).expanduser().resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def build_parser() -> argparse.ArgumentParser:
    """Build the local-only command parser."""

    parser = argparse.ArgumentParser(
        prog="by-gamedev-registry",
        description="Evidence-first Belarus game-development registry.",
    )
    commands = parser.add_subparsers(dest="command", required=True)

    init_parser = commands.add_parser("init", help="Initialize SQLite schema.")
    init_parser.add_argument("--database", required=True)

    ingest_parser = commands.add_parser(
        "ingest-candidates",
        help="Validate and import a raw batch as non-publishable level C.",
    )
    ingest_parser.add_argument("input", type=Path)
    ingest_parser.add_argument("--database", required=True)
    ingest_parser.add_argument("--bundle-output", type=Path)
    ingest_parser.add_argument("--report", type=Path)
    ingest_parser.add_argument("--trace", type=Path)

    review_parser = commands.add_parser(
        "review-candidates",
        help=(
            "Apply a hash-bound review and import only deterministically "
            "promoted A claims."
        ),
    )
    review_parser.add_argument("input", type=Path)
    review_parser.add_argument("review", type=Path)
    review_parser.add_argument("--database", required=True)
    review_parser.add_argument("--bundle-output", type=Path)
    review_parser.add_argument("--report", type=Path)
    review_parser.add_argument("--trace", type=Path)

    people_parser = commands.add_parser(
        "ingest-people",
        help="Import a public professional people batch as C/pending.",
    )
    people_parser.add_argument("input", type=Path)
    people_parser.add_argument("--database", required=True)
    people_parser.add_argument("--bundle-output", type=Path)
    people_parser.add_argument("--report", type=Path)
    people_parser.add_argument("--trace", type=Path)

    people_review_parser = commands.add_parser(
        "review-people",
        help="Apply a hash-bound independent review to a people batch.",
    )
    people_review_parser.add_argument("input", type=Path)
    people_review_parser.add_argument("review", type=Path)
    people_review_parser.add_argument("--database", required=True)
    people_review_parser.add_argument("--bundle-output", type=Path)
    people_review_parser.add_argument("--report", type=Path)
    people_review_parser.add_argument("--trace", type=Path)

    game_parser = commands.add_parser(
        "ingest-games",
        help="Import a game evidence batch as C/pending.",
    )
    game_parser.add_argument("input", type=Path)
    game_parser.add_argument("--database", required=True)
    game_parser.add_argument("--bundle-output", type=Path)
    game_parser.add_argument("--report", type=Path)
    game_parser.add_argument("--trace", type=Path)

    game_review_parser = commands.add_parser(
        "review-games",
        help="Apply a hash-bound independent review to a game batch.",
    )
    game_review_parser.add_argument("input", type=Path)
    game_review_parser.add_argument("review", type=Path)
    game_review_parser.add_argument("--database", required=True)
    game_review_parser.add_argument("--bundle-output", type=Path)
    game_review_parser.add_argument("--report", type=Path)
    game_review_parser.add_argument("--trace", type=Path)

    rereview_parser = commands.add_parser(
        "rereview",
        help="Apply a claim-hash-bound independent second review.",
    )
    rereview_parser.add_argument("review", type=Path)
    rereview_parser.add_argument("--database", required=True)
    rereview_parser.add_argument("--report", type=Path)
    rereview_parser.add_argument("--trace", type=Path)

    contact_parser = commands.add_parser(
        "ingest-contacts",
        help="Import public company contacts as C/pending.",
    )
    contact_parser.add_argument("input", type=Path)
    contact_parser.add_argument("--database", required=True)
    contact_parser.add_argument("--bundle-output", type=Path)
    contact_parser.add_argument("--report", type=Path)
    contact_parser.add_argument("--trace", type=Path)

    contact_review_parser = commands.add_parser(
        "review-contacts",
        help="Apply a hash-bound independent review to public contacts.",
    )
    contact_review_parser.add_argument("input", type=Path)
    contact_review_parser.add_argument("review", type=Path)
    contact_review_parser.add_argument("--database", required=True)
    contact_review_parser.add_argument("--bundle-output", type=Path)
    contact_review_parser.add_argument("--report", type=Path)
    contact_review_parser.add_argument("--trace", type=Path)

    people_relation_parser = commands.add_parser(
        "review-people-relations",
        help="Review employment and authorship claims from a people batch.",
    )
    people_relation_parser.add_argument("input", type=Path)
    people_relation_parser.add_argument("review", type=Path)
    people_relation_parser.add_argument("--database", required=True)
    people_relation_parser.add_argument("--bundle-output", type=Path)
    people_relation_parser.add_argument("--report", type=Path)
    people_relation_parser.add_argument("--trace", type=Path)

    import_parser = commands.add_parser(
        "import-bundle",
        help="Import an already strict RegistryBundle JSON file.",
    )
    import_parser.add_argument("input", type=Path)
    import_parser.add_argument("--database", required=True)
    import_parser.add_argument("--trace", type=Path)

    counts_parser = commands.add_parser("counts", help="Print dataset counts.")
    counts_parser.add_argument("--database", required=True)

    export_parser = commands.add_parser(
        "export",
        help="Export all ten datasets to deterministic JSON and CSV files.",
    )
    export_parser.add_argument("--database", required=True)
    export_parser.add_argument("--output", type=Path, required=True)
    export_parser.add_argument("--verified-only", action="store_true")
    export_parser.add_argument("--trace", type=Path)

    qa_parser = commands.add_parser("qa", help="Run deterministic QA gates.")
    qa_parser.add_argument("--database", required=True)
    qa_parser.add_argument("--output", type=Path)
    qa_parser.add_argument("--manual-reviews", type=Path)
    qa_parser.add_argument("--strict", action="store_true")
    qa_parser.add_argument("--trace", type=Path)

    schema_parser = commands.add_parser(
        "schema",
        help="Render the strict RegistryBundle JSON Schema.",
    )
    schema_parser.add_argument("--output", type=Path)

    request_parser = commands.add_parser(
        "agents-payload",
        help="Build an offline Responses multi-agent request without sending it.",
    )
    request_parser.add_argument("--task", required=True)
    request_parser.add_argument("--output", type=Path)

    trace_parser = commands.add_parser(
        "trace-verify",
        help="Verify the append-only local trace hash chain.",
    )
    trace_parser.add_argument("path", type=Path)

    return parser


def _append_trace(
    path: Path | None,
    event_type: str,
    payload: dict[str, object],
) -> None:
    if path is None:
        return
    TraceWriter(path.resolve()).append(
        actor="local_cli",
        event_type=event_type,
        payload=payload,
    )


def _handle_init(database_path: str) -> int:
    with RegistryDatabase(_database_path(database_path)) as database:
        payload = {
            "counts": database.counts(),
            "integrity_ok": database.integrity_check(),
        }
    print(_json_text(payload))
    return 0


def _handle_ingest(args: argparse.Namespace) -> int:
    bundle, report = ingest_candidate_file(args.input.resolve())
    with RegistryDatabase(_database_path(args.database)) as database:
        merged = merge_registry_bundles(database.load_bundle(), bundle)
        imported = database.import_bundle(merged)
        integrity_ok = database.integrity_check()
        persisted = database.counts()
    payload = {
        "ingest": report.to_dict(),
        "imported": imported,
        "persisted": persisted,
        "integrity_ok": integrity_ok,
    }
    if args.bundle_output is not None:
        _write_json(
            args.bundle_output.resolve(),
            bundle.model_dump(mode="json"),
        )
    if args.report is not None:
        _write_json(args.report.resolve(), payload)
    _append_trace(
        args.trace,
        "candidate_batch_ingested",
        {
            "companies": report.companies,
            "claims": report.claims,
            "downgraded_claims": report.downgraded_claims,
            "integrity_ok": integrity_ok,
        },
    )
    print(_json_text(payload))
    return 0 if integrity_ok else 1


def _handle_import(args: argparse.Namespace) -> int:
    bundle = RegistryBundle.model_validate_json(
        args.input.resolve().read_text(encoding="utf-8")
    )
    with RegistryDatabase(_database_path(args.database)) as database:
        merged = merge_registry_bundles(database.load_bundle(), bundle)
        imported = database.import_bundle(merged)
        payload = {
            "imported": imported,
            "persisted": database.counts(),
            "integrity_ok": database.integrity_check(),
        }
    _append_trace(
        args.trace,
        "strict_bundle_imported",
        {
            "record_counts": imported,
            "integrity_ok": payload["integrity_ok"],
        },
    )
    print(_json_text(payload))
    return 0 if payload["integrity_ok"] else 1


def _handle_review(args: argparse.Namespace) -> int:
    bundle, ingest_report, review = reviewed_candidate_file_to_bundle(
        args.input.resolve(),
        args.review.resolve(),
    )
    with RegistryDatabase(_database_path(args.database)) as database:
        existing = database.load_bundle()
        merged = merge_registry_bundles(existing, bundle)
        imported = database.import_bundle(merged)
        persisted = database.counts()
        integrity_ok = database.integrity_check()
    existing_companies = {company.id: company for company in existing.companies}
    incoming_company_ids = {company.id for company in bundle.companies}
    promoted_companies = sum(
        company.id in incoming_company_ids
        and company.confidence.value == "A"
        and (
            company.id not in existing_companies
            or existing_companies[company.id].confidence.value != "A"
        )
        for company in merged.companies
    )
    payload = {
        "review_id": review.id,
        "reviewer": review.reviewer,
        "ingest": ingest_report.to_dict(),
        "promoted_claims": count_promoted_claims(bundle.claims),
        "promoted_companies": promoted_companies,
        "total_level_a_companies": sum(
            company.confidence.value == "A" for company in merged.companies
        ),
        "imported": imported,
        "persisted": persisted,
        "integrity_ok": integrity_ok,
    }
    if args.bundle_output is not None:
        _write_json(
            args.bundle_output.resolve(),
            bundle.model_dump(mode="json"),
        )
    if args.report is not None:
        _write_json(args.report.resolve(), payload)
    _append_trace(
        args.trace,
        "candidate_review_applied",
        {
            "review_id": review.id,
            "promoted_claims": payload["promoted_claims"],
            "promoted_companies": promoted_companies,
            "integrity_ok": integrity_ok,
        },
    )
    print(_json_text(payload))
    return 0 if integrity_ok else 1


def _handle_people_ingest(args: argparse.Namespace) -> int:
    database_path = _database_path(args.database)
    with RegistryDatabase(database_path) as database:
        existing = database.load_bundle()
        bundle, report = people_batch_to_bundle(
            load_people_batch(args.input.resolve()),
            existing,
        )
        merged = merge_registry_bundles(existing, bundle)
        imported = database.import_bundle(merged)
        persisted = database.counts()
        integrity_ok = database.integrity_check()
    payload = {
        "ingest": report.to_dict(),
        "imported": imported,
        "persisted": persisted,
        "integrity_ok": integrity_ok,
    }
    if args.bundle_output is not None:
        _write_json(
            args.bundle_output.resolve(),
            bundle.model_dump(mode="json"),
        )
    if args.report is not None:
        _write_json(args.report.resolve(), payload)
    _append_trace(
        args.trace,
        "people_batch_ingested",
        {
            "people": report.people,
            "person_claims": report.person_claims,
            "derived_relation_claims": report.derived_relation_claims,
            "integrity_ok": integrity_ok,
        },
    )
    print(_json_text(payload))
    return 0 if integrity_ok else 1


def _handle_people_review(args: argparse.Namespace) -> int:
    database_path = _database_path(args.database)
    with RegistryDatabase(database_path) as database:
        existing = database.load_bundle()
        bundle, ingest_report, review, review_report = reviewed_people_file_to_bundle(
            args.input.resolve(),
            args.review.resolve(),
            existing,
        )
        merged = merge_registry_bundles(existing, bundle)
        imported = database.import_bundle(merged)
        persisted = database.counts()
        integrity_ok = database.integrity_check()
    payload = {
        "review_id": review.id,
        "reviewer": review.reviewer,
        "ingest": ingest_report.to_dict(),
        "review": review_report.to_dict(),
        "imported": imported,
        "persisted": persisted,
        "integrity_ok": integrity_ok,
    }
    if args.bundle_output is not None:
        _write_json(
            args.bundle_output.resolve(),
            bundle.model_dump(mode="json"),
        )
    if args.report is not None:
        _write_json(args.report.resolve(), payload)
    _append_trace(
        args.trace,
        "people_review_applied",
        {
            "review_id": review.id,
            "promoted_claims": review_report.promoted_claims,
            "promoted_people": review_report.promoted_people,
            "deterministic_blocks": review_report.deterministic_blocks,
            "integrity_ok": integrity_ok,
        },
    )
    print(_json_text(payload))
    return 0 if integrity_ok else 1


def _handle_game_ingest(args: argparse.Namespace) -> int:
    database_path = _database_path(args.database)
    with RegistryDatabase(database_path) as database:
        existing = database.load_bundle()
        bundle, report = game_batch_to_bundle(
            load_game_batch(args.input.resolve()),
            existing,
        )
        merged = merge_registry_bundles(existing, bundle)
        imported = database.import_bundle(merged)
        persisted = database.counts()
        integrity_ok = database.integrity_check()
    payload = {
        "ingest": report.to_dict(),
        "imported": imported,
        "persisted": persisted,
        "integrity_ok": integrity_ok,
    }
    if args.bundle_output is not None:
        _write_json(args.bundle_output.resolve(), bundle.model_dump(mode="json"))
    if args.report is not None:
        _write_json(args.report.resolve(), payload)
    _append_trace(
        args.trace,
        "game_batch_ingested",
        {
            "games": report.games,
            "game_claims": report.game_claims,
            "relation_claims": report.relation_claims,
            "integrity_ok": integrity_ok,
        },
    )
    print(_json_text(payload))
    return 0 if integrity_ok else 1


def _handle_game_review(args: argparse.Namespace) -> int:
    database_path = _database_path(args.database)
    with RegistryDatabase(database_path) as database:
        existing = database.load_bundle()
        bundle, ingest_report, review = reviewed_game_file_to_bundle(
            args.input.resolve(),
            args.review.resolve(),
            existing,
        )
        merged = merge_registry_bundles(existing, bundle)
        imported = database.import_bundle(merged)
        persisted = database.counts()
        integrity_ok = database.integrity_check()
    promoted_claims = count_promoted_claims(bundle.claims)
    payload = {
        "review_id": review.id,
        "reviewer": review.reviewer,
        "ingest": ingest_report.to_dict(),
        "promoted_claims": promoted_claims,
        "total_level_a_games": sum(
            game.confidence.value == "A" for game in merged.games
        ),
        "total_level_a_company_game_relations": sum(
            relation.confidence.value == "A"
            and relation.relation_type.value == "company_game"
            for relation in merged.relations
        ),
        "imported": imported,
        "persisted": persisted,
        "integrity_ok": integrity_ok,
    }
    if args.bundle_output is not None:
        _write_json(args.bundle_output.resolve(), bundle.model_dump(mode="json"))
    if args.report is not None:
        _write_json(args.report.resolve(), payload)
    _append_trace(
        args.trace,
        "game_review_applied",
        {
            "review_id": review.id,
            "promoted_claims": promoted_claims,
            "total_level_a_games": payload["total_level_a_games"],
            "integrity_ok": integrity_ok,
        },
    )
    print(_json_text(payload))
    return 0 if integrity_ok else 1


def _handle_rereview(args: argparse.Namespace) -> int:
    review = load_independent_review(args.review.resolve())
    database_path = _database_path(args.database)
    with RegistryDatabase(database_path) as database:
        existing = database.load_bundle()
        reviewed, report = apply_independent_review(existing, review)
        merged = merge_registry_bundles(existing, reviewed)
        imported = database.import_bundle(merged)
        persisted = database.counts()
        integrity_ok = database.integrity_check()
    payload = {
        "review_id": review.id,
        "reviewer": review.reviewer,
        "review": report.to_dict(),
        "imported": imported,
        "persisted": persisted,
        "integrity_ok": integrity_ok,
    }
    if args.report is not None:
        _write_json(args.report.resolve(), payload)
    _append_trace(
        args.trace,
        "independent_rereview_applied",
        {
            "review_id": review.id,
            "approved": report.approved,
            "rejected": report.rejected,
            "updated_claims": report.updated_claims,
            "integrity_ok": integrity_ok,
        },
    )
    print(_json_text(payload))
    return 0 if integrity_ok else 1


def _handle_contact_ingest(args: argparse.Namespace) -> int:
    database_path = _database_path(args.database)
    with RegistryDatabase(database_path) as database:
        existing = database.load_bundle()
        bundle, report = contact_batch_to_bundle(
            load_contact_batch(args.input.resolve()),
            existing,
        )
        merged = merge_registry_bundles(existing, bundle)
        imported = database.import_bundle(merged)
        persisted = database.counts()
        integrity_ok = database.integrity_check()
    payload = {
        "ingest": report.to_dict(),
        "imported": imported,
        "persisted": persisted,
        "integrity_ok": integrity_ok,
    }
    if args.bundle_output is not None:
        _write_json(args.bundle_output.resolve(), bundle.model_dump(mode="json"))
    if args.report is not None:
        _write_json(args.report.resolve(), payload)
    _append_trace(
        args.trace,
        "contact_batch_ingested",
        {
            "contacts": report.contacts,
            "claims": report.claims,
            "unknown_companies": report.unknown_companies,
            "integrity_ok": integrity_ok,
        },
    )
    print(_json_text(payload))
    return 0 if integrity_ok else 1


def _handle_contact_review(args: argparse.Namespace) -> int:
    database_path = _database_path(args.database)
    with RegistryDatabase(database_path) as database:
        existing = database.load_bundle()
        bundle, ingest_report, review = reviewed_contact_file_to_bundle(
            args.input.resolve(),
            args.review.resolve(),
            existing,
        )
        merged = merge_registry_bundles(existing, bundle)
        imported = database.import_bundle(merged)
        persisted = database.counts()
        integrity_ok = database.integrity_check()
    payload = {
        "review_id": review.id,
        "reviewer": review.reviewer,
        "ingest": ingest_report.to_dict(),
        "promoted_claims": count_promoted_claims(bundle.claims),
        "total_level_a_contacts": sum(
            contact.confidence.value == "A" for contact in merged.contacts
        ),
        "imported": imported,
        "persisted": persisted,
        "integrity_ok": integrity_ok,
    }
    if args.bundle_output is not None:
        _write_json(args.bundle_output.resolve(), bundle.model_dump(mode="json"))
    if args.report is not None:
        _write_json(args.report.resolve(), payload)
    _append_trace(
        args.trace,
        "contact_review_applied",
        {
            "review_id": review.id,
            "promoted_claims": payload["promoted_claims"],
            "total_level_a_contacts": payload["total_level_a_contacts"],
            "integrity_ok": integrity_ok,
        },
    )
    print(_json_text(payload))
    return 0 if integrity_ok else 1


def _handle_people_relation_review(args: argparse.Namespace) -> int:
    database_path = _database_path(args.database)
    with RegistryDatabase(database_path) as database:
        existing = database.load_bundle()
        bundle, ingest_report, review = reviewed_people_relations_file_to_bundle(
            args.input.resolve(),
            args.review.resolve(),
            existing,
        )
        merged = merge_registry_bundles(existing, bundle)
        imported = database.import_bundle(merged)
        persisted = database.counts()
        integrity_ok = database.integrity_check()
    payload = {
        "review_id": review.id,
        "reviewer": review.reviewer,
        "ingest": ingest_report.to_dict(),
        "promoted_claims": count_promoted_claims(bundle.claims),
        "total_level_a_person_relations": sum(
            relation.confidence.value == "A"
            and relation.relation_type.value in {"person_company", "person_game"}
            for relation in merged.relations
        ),
        "imported": imported,
        "persisted": persisted,
        "integrity_ok": integrity_ok,
    }
    if args.bundle_output is not None:
        _write_json(args.bundle_output.resolve(), bundle.model_dump(mode="json"))
    if args.report is not None:
        _write_json(args.report.resolve(), payload)
    _append_trace(
        args.trace,
        "people_relation_review_applied",
        {
            "review_id": review.id,
            "promoted_claims": payload["promoted_claims"],
            "total_level_a_person_relations": payload["total_level_a_person_relations"],
            "integrity_ok": integrity_ok,
        },
    )
    print(_json_text(payload))
    return 0 if integrity_ok else 1


def _handle_counts(database_path: str) -> int:
    with RegistryDatabase(_database_path(database_path)) as database:
        payload = {
            "counts": database.counts(),
            "integrity_ok": database.integrity_check(),
        }
    print(_json_text(payload))
    return 0 if payload["integrity_ok"] else 1


def _handle_export(args: argparse.Namespace) -> int:
    with RegistryDatabase(_database_path(args.database)) as database:
        manifest = export_database(
            database,
            args.output.resolve(),
            verified_only=args.verified_only,
        )
    payload = {
        output_format: {dataset: str(path) for dataset, path in sorted(paths.items())}
        for output_format, paths in sorted(manifest.items())
    }
    _append_trace(
        args.trace,
        "registry_exported",
        {
            "verified_only": args.verified_only,
            "dataset_count": len(manifest["json"]),
        },
    )
    print(_json_text(payload))
    return 0


def _handle_qa(args: argparse.Namespace) -> int:
    manual_reviews = ()
    if args.manual_reviews is not None:
        manual_reviews = _MANUAL_REVIEW_ADAPTER.validate_json(
            args.manual_reviews.resolve().read_text(encoding="utf-8")
        )
    with RegistryDatabase(_database_path(args.database)) as database:
        report = audit_bundle(database.load_bundle(), manual_reviews)
    payload = report.to_dict()
    if args.output is not None:
        _write_json(args.output.resolve(), payload)
    _append_trace(
        args.trace,
        "qa_completed",
        {
            "passed": report.passed,
            "issue_count": len(report.issues),
            "metric_count": len(report.metrics),
        },
    )
    print(_json_text(payload))
    return 1 if args.strict and not report.passed else 0


def _handle_schema(output: Path | None) -> int:
    payload = RegistryBundle.model_json_schema(mode="serialization")
    if output is not None:
        _write_json(output.resolve(), payload)
    else:
        print(_json_text(payload))
    return 0


def _handle_agents_payload(task: str, output: Path | None) -> int:
    payload = build_responses_multi_agent_request(
        task,
        load_agent_pipeline(),
    )
    if output is not None:
        _write_json(output.resolve(), payload)
    else:
        print(_json_text(payload))
    return 0


def _handle_trace_verify(path: Path) -> int:
    valid = path.resolve().is_file() and verify_trace(path.resolve())
    print(_json_text({"path": str(path.resolve()), "valid": valid}))
    return 0 if valid else 1


def main(argv: Sequence[str] | None = None) -> int:
    """Execute one local command and return a process exit code."""

    args = build_parser().parse_args(argv)
    if args.command == "init":
        return _handle_init(args.database)
    if args.command == "ingest-candidates":
        return _handle_ingest(args)
    if args.command == "import-bundle":
        return _handle_import(args)
    if args.command == "review-candidates":
        return _handle_review(args)
    if args.command == "ingest-people":
        return _handle_people_ingest(args)
    if args.command == "review-people":
        return _handle_people_review(args)
    if args.command == "ingest-games":
        return _handle_game_ingest(args)
    if args.command == "review-games":
        return _handle_game_review(args)
    if args.command == "rereview":
        return _handle_rereview(args)
    if args.command == "ingest-contacts":
        return _handle_contact_ingest(args)
    if args.command == "review-contacts":
        return _handle_contact_review(args)
    if args.command == "review-people-relations":
        return _handle_people_relation_review(args)
    if args.command == "counts":
        return _handle_counts(args.database)
    if args.command == "export":
        return _handle_export(args)
    if args.command == "qa":
        return _handle_qa(args)
    if args.command == "schema":
        return _handle_schema(args.output)
    if args.command == "agents-payload":
        return _handle_agents_payload(args.task, args.output)
    if args.command == "trace-verify":
        return _handle_trace_verify(args.path)
    raise AssertionError(f"unhandled command: {args.command}")


if __name__ == "__main__":
    raise SystemExit(main())
