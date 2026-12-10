import argparse
import json
from pathlib import Path
import random
from statistics import quantiles
import sys
from tempfile import TemporaryDirectory
from time import perf_counter
import tracemalloc

from .gateway.service import Gateway
from .http import serve
from .qualification.contracts import View


FIXTURE = Path(__file__).resolve().parents[2] / "data" / "maintenance.json"


def parser() -> argparse.ArgumentParser:
    cli = argparse.ArgumentParser(description="Vector-index maintenance and query gateway")
    cli.add_argument("--db", default=".roundkey/index.db", help="Path to the local SQLite database")
    sub = cli.add_subparsers(dest="action", required=True)
    load = sub.add_parser("load", help="Register an index maintenance file")
    load.add_argument("file", nargs="?", type=Path, default=FIXTURE)
    for name in ("preview", "search", "resume", "close", "activate", "floor", "reserve", "status"):
        command = sub.add_parser(name)
        command.add_argument("tenant")
        if name in ("preview", "activate"):
            command.add_argument("release")
        if name in ("preview", "search", "resume", "close"):
            command.add_argument("query")
        if name == "search":
            command.add_argument("--size", type=int, default=20)
        if name in ("resume", "close"):
            command.add_argument("cursor")
        if name in ("floor", "reserve"):
            command.add_argument("value", type=int)
    codec = sub.add_parser("round", help="Check a codec round over an integer range")
    codec.add_argument("round")
    codec.add_argument("lower", type=int)
    codec.add_argument("upper", type=int)
    journal = sub.add_parser("journal", help="Inspect collected readings")
    journal.add_argument("release")
    journal.add_argument("query")
    review = sub.add_parser("inspect", help="Inspect serving state and collector evidence")
    views = review.add_subparsers(dest="inspection", required=True)
    for name in ("audit", "coverage", "inventory", "sessions", "catalog", "verify-rounds"):
        view = views.add_parser(name)
        if name in ("audit", "sessions"):
            view.add_argument("tenant")
        if name in ("audit", "coverage", "catalog"):
            view.add_argument("release")
        if name in ("sessions", "catalog"):
            view.add_argument("query")
        if name == "verify-rounds":
            view.add_argument("file", type=Path)
    sweep = sub.add_parser("sweep", help="Program, collect and deliver a device sweep")
    operations = sweep.add_subparsers(dest="operation", required=True)
    operations.add_parser("setup").add_argument("file", type=Path)
    for name in ("preview", "program", "capture", "status", "finish", "deliver", "export", "recommend"):
        operation = operations.add_parser(name)
        operation.add_argument("device")
        if name != "preview":
            operation.add_argument("window")
        if name == "program":
            operation.add_argument("profile")
        if name == "capture":
            operation.add_argument("target")
            operation.add_argument("native_score", type=int)
    add = sub.add_parser("ingest", help="Read an array of collector records")
    add.add_argument("file", type=Path)
    server = sub.add_parser("serve")
    server.add_argument("--host", default="127.0.0.1")
    server.add_argument("--port", type=int, default=21360)
    sub.add_parser("demo", help="Run a transient maintenance and paging session")
    bench = sub.add_parser("bench")
    bench.add_argument("--runs", type=int, default=200)
    fuzz = sub.add_parser("fuzz")
    fuzz.add_argument("--trials", type=int, default=20)
    fuzz.add_argument("--seed", type=int, default=1533)
    return cli


def demo() -> dict:
    with TemporaryDirectory() as root:
        location = str(Path(root) / "index.db")
        with Gateway(location) as gateway:
            snapshot = gateway.load(FIXTURE)
            preview = gateway.preview("semantic", "micro-b", "q-route")
            first = gateway.search("semantic", "q-route", 1)
        with Gateway(location) as gateway:
            second = gateway.resume("semantic", "q-route", first["cursor"])
            gateway.set_floor("semantic", 60)
            gateway.activate("semantic", "micro-b")
            easy = gateway.search("semantic", "q-easy")
        return {"boot": snapshot, "preview": preview, "first": first, "second": second, "easy": easy}


def benchmark(runs: int) -> dict:
    if not 2 <= runs <= 10000:
        raise ValueError("runs must be from 2 through 10000")
    samples = []
    with Gateway() as gateway:
        gateway.load(FIXTURE)
        tracemalloc.start()
        try:
            for _ in range(runs):
                start = perf_counter()
                gateway.preview("semantic", "micro-b", "q-route")
                samples.append(perf_counter() - start)
            _, peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
    return {"runs": runs, "throughput_per_second": runs / sum(samples),
            "p95_ms": quantiles(samples, n=20, method="inclusive")[18] * 1000, "peak_bytes": peak}


def fuzz(seed: int, trials: int) -> dict:
    if not 1 <= trials <= 1000:
        raise ValueError("trials must be from 1 through 1000")
    rng = random.Random(seed)
    fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
    with Gateway() as gateway:
        gateway.load(FIXTURE)
        for _ in range(trials):
            low = rng.randrange(101)
            high = rng.randrange(low, 101)
            rows = fixture["readings"].copy()
            rng.shuffle(rows)
            if gateway.ingest(rows) != {"inserted": 0, "replayed": len(rows)}:
                raise RuntimeError("replay changed the journal")
            curve = gateway.qualification.sweep("native-a", "q-route", low, high)["curve"]
            for step in curve:
                result = gateway.qualification.evaluate(View("native-a", "q-route", step["floor"]))
                if step["admitted"] != len(result.admitted()):
                    raise RuntimeError("threshold sweep disagrees with single query")
    return {"seed": seed, "trials": trials, "ok": True}


def inspect(gateway: Gateway, args: argparse.Namespace) -> dict:
    match args.inspection:
        case "audit":
            return gateway.audit(args.tenant, args.release)
        case "coverage":
            return gateway.coverage(args.release)
        case "inventory":
            return gateway.inventory()
        case "sessions":
            return gateway.sessions(args.tenant, args.query)
        case "catalog":
            return gateway.catalog.export_query(args.release, args.query)
        case "verify-rounds":
            return gateway.verify_rounds(json.loads(args.file.read_text(encoding="utf-8")))
    raise RuntimeError(f"unknown inspection: {args.inspection}")


def sweep_command(gateway: Gateway, args: argparse.Namespace) -> dict:
    if args.operation == "setup":
        return gateway.sweep_setup(json.loads(args.file.read_text(encoding="utf-8")))
    if args.operation == "preview":
        return gateway.sweep_preview(args.device)
    coordinates = (args.device, args.window)
    if args.operation == "recommend":
        return gateway.sweep_recommend(*coordinates)
    if args.operation == "program":
        return gateway.sweep_program(*coordinates, args.profile)
    if args.operation == "capture":
        return gateway.sweep_capture(*coordinates, args.target, args.native_score)
    if args.operation == "status":
        return gateway.sweep_status(*coordinates)
    if args.operation == "finish":
        return gateway.sweep_finish(*coordinates)
    if args.operation == "deliver":
        return gateway.sweep_deliver(*coordinates)
    if args.operation == "export":
        return gateway.sweep_export(*coordinates)
    raise RuntimeError(f"unknown sweep operation: {args.operation}")


def run(args: argparse.Namespace) -> dict | None:
    if args.action == "demo":
        return demo()
    if args.action == "bench":
        return benchmark(args.runs)
    if args.action == "fuzz":
        return fuzz(args.seed, args.trials)
    if args.action == "serve":
        serve(args.db, args.host, args.port)
        return None
    with Gateway(args.db) as gateway:
        match args.action:
            case "load":
                return gateway.load(args.file)
            case "preview":
                return gateway.preview(args.tenant, args.release, args.query)
            case "search":
                return gateway.search(args.tenant, args.query, args.size)
            case "resume":
                return gateway.resume(args.tenant, args.query, args.cursor)
            case "close":
                return gateway.close_cursor(args.tenant, args.query, args.cursor)
            case "activate":
                return gateway.activate(args.tenant, args.release)
            case "floor":
                return gateway.set_floor(args.tenant, args.value)
            case "reserve":
                return gateway.reserve(args.tenant, args.value)
            case "status":
                return gateway.status(args.tenant)
            case "round":
                return gateway.books.describe_range(args.round, args.lower, args.upper)
            case "journal":
                return gateway.telemetry.describe(args.release, args.query)
            case "sweep":
                return sweep_command(gateway, args)
            case "inspect":
                return inspect(gateway, args)
            case "ingest":
                return gateway.ingest(json.loads(args.file.read_text(encoding="utf-8")))
    raise RuntimeError(f"unknown action: {args.action}")


def main() -> int:
    try:
        result = run(parser().parse_args())
        if result is not None:
            print(json.dumps(result, sort_keys=True))
        return 0
    except (ValueError, LookupError, OSError) as exc:
        print(str(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
