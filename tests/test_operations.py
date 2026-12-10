from argparse import Namespace
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import subprocess
import sys
from unittest.mock import patch

from roundkey.__main__ import main, parser, run
from roundkey.gateway.service import Gateway
from roundkey.http import dispatch
from support import FIXTURE, PathsCase, items


class TestOperations(PathsCase):
    def prepare(self):
        db = str(self.location())
        with Gateway(db) as gateway:
            gateway.load(FIXTURE)
        return db

    def command(self, location, *arguments):
        root = FIXTURE.parent.parent
        return subprocess.run([sys.executable, "-B", "-m", "roundkey", "--db", location, *arguments],
                              cwd=root, env=dict(os.environ, PYTHONPATH=str(root / "src")),
                              capture_output=True, text=True, check=False)

    def invoke_main(self, location, *arguments):
        stdout, stderr = StringIO(), StringIO()
        argv = ["roundkey", "--db", location, *arguments]
        with patch.object(sys, "argv", argv), redirect_stdout(stdout), redirect_stderr(stderr):
            code = main()
        return code, stdout.getvalue(), stderr.getvalue()

    def test_inspect_includes_canonical_candidate_identifiers(self):
        db = self.prepare()
        args = parser().parse_args(["--db", db, "inspect", "catalog", "micro-b", "q-route"])
        observed = run(args)
        self.assertEqual(observed["release"], "micro-b")
        self.assertEqual([row["item"] for row in observed["candidates"]],
                         ["amber", "birch", "cedar", "dune", "oak"])
        self.assertTrue(all("score" not in row for row in observed["candidates"]))

    def test_cli_checkpoint_survives_process_exit(self):
        db = self.prepare()
        first_result = self.command(db, "search", "semantic", "q-route", "--size", "1")
        self.assertEqual(first_result.returncode, 0, first_result.stderr)
        first = json.loads(first_result.stdout)
        self.assertEqual(items(first), ["amber"])
        code, stdout, stderr = self.invoke_main(db, "resume", "semantic", "q-route", first["cursor"])
        self.assertEqual(code, 0, stderr)
        second = json.loads(stdout)
        self.assertEqual(items(second), ["cedar"])
        self.assertEqual(second["view"], first["view"])

    def test_inspect_handles_invalid_request(self):
        db = self.prepare()
        code, stdout, stderr = self.invoke_main(db, "inspect", "catalog", "micro-b", "unknown")
        self.assertEqual(code, 2)
        self.assertEqual(stdout, "")
        self.assertIn("query unknown absent", stderr)

    def test_close_issued_cursor_via_http(self):
        db = self.prepare()
        initial = {"tenant": "semantic", "query": "q-route"}
        first = dispatch("POST", "/search", dict(initial, size=1), db)[1]
        request = dict(initial, cursor=first["cursor"])
        self.assertEqual(dispatch("POST", "/sessions", initial, db)[1]["open"], 1)
        self.assertEqual(dispatch("POST", "/close", request, db)[1], {"closed": True})
        self.assertEqual(dispatch("POST", "/sessions", initial, db)[1]["open"], 0)
        self.assertEqual(dispatch("POST", "/resume", request, db)[0], 404)

    def test_registered_round_can_be_sampled_and_used(self):
        db = self.prepare()
        spec = {"round": "diag", "shift": -4, "width": 9, "max_code": 8}
        self.assertEqual(dispatch("POST", "/round", {"payload": spec}, db), (200, {"registered": True}))
        capture = {"diag": [{"native": 40, "observed": 4}, {"native": 0, "observed": 0}]}
        returned = dispatch("POST", "/rounds/verify", {"captures": capture}, db)[1]
        self.assertEqual(returned["results"][0]["matched"], 2)
        capture_row = ["micro-b", "q-easy", "amber", "a2", "diag", 8]
        self.assertEqual(dispatch("POST", "/ingest", {"readings": [capture_row]}, db)[1]["inserted"], 1)
        with Gateway(db) as gateway:
            self.assertEqual(gateway.telemetry.release_counts("micro-b")["stored"]["diag"], 1)

    def test_http_ingestion_requires_an_array(self):
        db = self.prepare()
        for readings in (None, "reading", {"reading": 1}):
            with self.subTest(readings=readings):
                status, response = dispatch("POST", "/ingest", {"readings": readings}, db)
                self.assertEqual(status, 400)
                self.assertEqual(response["error"], "readings must be an array")
        with Gateway(db) as gateway:
            self.assertEqual(gateway.telemetry.release_counts("micro-b")["stored"], {"base": 7, "left": 5})

    def test_invalid_bootstrap_leaves_pool_unconfigured(self):
        db = str(self.location())
        source = Path(db).with_name("invalid.json")
        source.write_text('{"tenant":"semantic","releases":[]}', encoding="utf-8")
        with Gateway(db) as gateway:
            with self.assertRaisesRegex(ValueError, "required fields"):
                gateway.load(source)
            with self.assertRaisesRegex(LookupError, "no pool"):
                gateway.residency.pool()
        with Gateway(db) as reader:
            self.assertEqual(reader.catalog.list_releases(), [])

    def test_cli_inventory_reports_capacity_after_real_reservation(self):
        db = self.prepare()
        with Gateway(db) as gateway:
            gateway.activate("semantic", "micro-b")
            gateway.reserve("catalog", 6)
        observed = run(Namespace(db=db, action="inspect", inspection="inventory"))
        self.assertEqual(observed["capacity"], {"limit": 12, "index_blocks": 5, "reserved_blocks": 6, "available": 1})
        self.assertEqual(observed["reservations"], {"catalog": 6})
        self.assertEqual(observed["active"][0]["release"], "micro-b")
