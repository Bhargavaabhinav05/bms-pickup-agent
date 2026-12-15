"""Verify the prescription demo and test Cognee requests without cloud credentials."""

import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory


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


def main():
    repo = Path(__file__).resolve().parents[1]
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
        checks = {
            "RX-101": ("staff can prepare the order", "3 of 3 available", "Staff preparation:"),
            "RX-102": ("Some requested items", "4 of 7 available", "2026-12-17",
                       "0 available, 17 requested", "Restock alert"),
            "RX-103": ("out of stock", "0 of 2 available", "2026-12-18", "Restock alert",
                       "Staff shortage notice"),
            "RX-104": ("Restock date pending", "Estimated earliest complete pickup: pending",
                       "minimum 2", "Restock alert"),
        }
        for order, expected in checks.items():
            review = run("review", order)
            assert review.returncode == 0, review.stderr
            for fragment in expected:
                assert fragment in review.stdout, (order, fragment, review.stdout)
            print(f"PASS {order}")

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
    main()
