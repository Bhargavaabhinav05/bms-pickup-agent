"""Verify four fictional prescriptions with stubbed or live services."""

import argparse
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from evaluate import aisa_judge, ReviewError


CASES = {
    "RX-101": ("All requested items are in stock; staff can prepare the order.",
               ("staff can prepare the order", "3 of 3 available", "Staff preparation:")),
    "RX-102": ("Some items are available. Four of seven units of B can be filled now; the "
               "second shipment makes December 17 the estimated restock. Preparing this order "
               "leaves zero available units of B and triggers a restock alert. Weekly demand is 17 units.",
               ("Some requested items", "4 of 7 available", "2026-12-17",
                "0 available, 17 requested", "Restock alert")),
    "RX-103": ("None of the requested units are in stock. Give December 18 as an estimate for "
               "complete pickup after staff preparation, and show staff shortage and restock alerts.",
               ("out of stock", "0 of 2 available", "2026-12-18", "Restock alert",
                "Staff shortage notice")),
    "RX-104": ("The order is partially available. No confirmed shipment covers the shortage "
               "of D, so the earliest complete pickup date is pending. D has a minimum of two units.",
               ("Restock date pending", "Estimated earliest complete pickup: pending",
                "minimum 2", "Restock alert")),
}

HARNESS = '''
from email import policy
from email.parser import BytesParser
from io import BytesIO
import json
from pathlib import Path
import sys

import bms_inventory
import bms_pickup

state = Path(sys.argv.pop(1))

class FakeCloud:
    def open(self, request, timeout):
        assert request.get_header("X-api-key") == "fixture-key"
        assert request.get_header("X-tenant-id") == "test"
        if request.full_url.endswith("/remember"):
            header = "Content-Type: " + request.get_header("Content-type") + "\\r\\n\\r\\n"
            form = BytesParser(policy=policy.default).parsebytes(header.encode() + request.data)
            documents = {part.get_filename(): part.get_payload(decode=True).decode("utf-8")
                         for part in form.iter_parts() if part.get_filename()}
            assert set(documents) == set(bms_inventory.DOCUMENTS)
            state.write_text(json.dumps(documents), encoding="utf-8")
            result = {"status": "completed"}
        else:
            assert request.full_url.endswith("/recall")
            query = json.loads(request.data)
            assert query["datasets"] == [bms_inventory.DATASET]
            assert "staff alert recipient" in query["query"]
            documents = json.loads(state.read_text(encoding="utf-8"))
            result = [{"text": text, "datasetName": bms_inventory.DATASET}
                      for text in documents.values()]
        return BytesIO(json.dumps(result).encode())

bms_pickup.build_opener = lambda *args: FakeCloud()
raise SystemExit(bms_inventory.main())
'''


def assert_review(order, result, expected):
    if result.returncode:
        raise ReviewError(f"{order} review failed. {result.stderr.strip()}")
    missing = [fragment for fragment in expected if fragment not in result.stdout]
    if missing:
        raise ReviewError(f"{order} did not contain expected results: {', '.join(missing)}")


def evaluate_live(repo):
    key = os.getenv("AISA_API_KEY", "").strip()
    model = os.getenv("AISA_MODEL", "").strip()
    if not key or not model:
        raise ReviewError("Set AISA_API_KEY and AISA_MODEL for live grading.")
    dataset = os.getenv("COGNEE_DATASET", "bms-prescription-inventory")
    failed = []
    for order, (expectation, fragments) in CASES.items():
        result = subprocess.run(
            [sys.executable, "-m", "bms_inventory", "--dataset", dataset, "review", order],
            cwd=repo, capture_output=True, text=True, timeout=90,
        )
        assert_review(order, result, fragments)
        print(result.stdout.rstrip(), flush=True)
        passed = aisa_judge({
            "question": f"Review fictional prescription {order} for availability and restock alerts.",
            "expected": expectation,
        }, result.stdout, key, model)
        print(f"{'PASS' if passed else 'FAIL'} {order} (live Cognee and AIsa)", flush=True)
        if not passed:
            failed.append(order)
    if failed:
        raise ReviewError(f"AIsa marked these cases as failing: {', '.join(failed)}.")


def evaluate_offline(repo):
    with TemporaryDirectory() as folder:
        state = Path(folder) / "cognee.json"

        def run(*args):
            return subprocess.run(
                [sys.executable, "-c", HARNESS, str(state), *args],
                cwd=repo, capture_output=True, text=True, timeout=10,
                env={**os.environ, "COGNEE_API_URL": "https://tenant-test.gcp.cognee.ai",
                     "COGNEE_API_KEY": "fixture-key"},
            )

        result = run("ingest")
        assert result.returncode == 0, result.stderr
        for order, (_, expected) in CASES.items():
            assert_review(order, run("review", order), expected)
            print(f"PASS {order}")

        assert_review("RX-SAMPLE", run("review-sample", "--", "DEMO-A=2,DEMO-B=7"),
                      ("Prescription RX-SAMPLE", "2 of 2 available", "0 of 7 available",
                       "2026-12-17", "24 requested"))
        invalid = run("review-sample", "--", "DEMO-A=2,DEMO-A=3")
        assert invalid.returncode == 1 and "appear once" in invalid.stderr
        print("PASS new sample prescription and duplicate validation")

        report = run("stock")
        assert report.returncode == 0, report.stderr
        assert "Sample medicine B: 4 available, 17 requested" in report.stdout
        assert "Sample medicine D: 1 available, 2 requested" in report.stdout
        original = state.read_text(encoding="utf-8")
        state.write_text(original.replace("Default minimum available: 5.", "Default minimum available: 3."),
                         encoding="utf-8")
        changed = run("stock")
        assert changed.returncode == 0, changed.stderr
        line = next(line for line in changed.stdout.splitlines() if "Sample medicine B:" in line)
        assert "minimum 3" in line and "Restock alert" not in line
        print("PASS Cognee threshold change affects alerts at runtime")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="Run with Cognee Cloud and AIsa")
    args = parser.parse_args()
    repo = Path(__file__).resolve().parents[1]
    try:
        if args.live:
            evaluate_live(repo)
        else:
            evaluate_offline(repo)
    except (ReviewError, subprocess.TimeoutExpired) as error:
        sys.exit(f"Error: {error}")
