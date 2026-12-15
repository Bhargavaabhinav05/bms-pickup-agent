"""Exercise the CLI in separate processes using the supplied fictional fixtures."""

import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory


# Intercept the HTTP transport so the CLI still builds and parses real API payloads.
HARNESS = '''
from email import policy
from email.parser import BytesParser
from io import BytesIO
import json
from pathlib import Path
import sys
import bms_pickup

state = Path(sys.argv.pop(1))

class FakeCloud:
    def open(self, request, timeout):
        assert request.get_header("X-api-key") == "stub-key"
        assert request.get_method() == "POST"
        if request.full_url == "https://cognee.example/api/v1/remember":
            header = "Content-Type: " + request.get_header("Content-type") + "\\r\\n\\r\\n"
            form = BytesParser(policy=policy.default).parsebytes(header.encode() + request.data)
            parts = {part.get_filename() or part.get_param("name", header="content-disposition"):
                     part.get_payload(decode=True).decode("utf-8") for part in form.iter_parts()}
            assert parts.pop("run_in_background") == "false"
            assert parts.pop("self_improvement") == "false"
            dataset = parts.pop("datasetName")
            assert set(parts) == {"pickup-exception-policy.md", "riverside-shift-note.md"}
            state.write_text(json.dumps({"dataset": dataset, "docs": parts}), encoding="utf-8")
            result = {"status": "completed"}
        else:
            assert request.full_url == "https://cognee.example/api/v1/recall"
            remembered = json.loads(state.read_text(encoding="utf-8"))
            query = json.loads(request.data)
            assert query["datasets"] == [remembered["dataset"]]
            assert query["search_type"] == "CHUNKS" and "missing reserved bag" in query["query"]
            result = [{"text": text, "source": "graph", "datasetName": remembered["dataset"]}
                      for text in remembered["docs"].values()]
        return BytesIO(json.dumps(result).encode())

bms_pickup.build_opener = lambda *args: FakeCloud()
raise SystemExit(bms_pickup.main())
'''

CHECKS = {
    "riverside-missing-bag": (
        ("Hold handoff", "pickup shelf", "reservation record", "Ticket draft", "OPS-17",
         "Notify the Riverside shift lead", "Lakeside is a possible option", "verify availability",
         "customer confirmation", "BMS-PICKUP-POLICY", "BMS-SHIFT-RIVERSIDE", "row BMS-104"),
        (),
    ),
    "lakeside-missing-bag": (("Hold handoff", "stock-discrepancy ticket"), ("OPS-17", "shift lead")),
    "riverside-bag-present": (("bag on the shelf", "escalation does not apply"), ("OPS-17", "ticket")),
    "unknown-order": (("could not be verified", "correct ID or a verified order record"),
                      ("Ready", "Riverside", "Lakeside", "ticket", "OPS-17")),
}


def main(data_dir):
    repo = Path(__file__).resolve().parents[1]
    cases = json.loads((data_dir / "evaluation-cases.json").read_text(encoding="utf-8-sig"))
    assert {case["id"] for case in cases} == CHECKS.keys()
    with TemporaryDirectory() as directory:
        isolated = Path(directory)
        state = isolated / "cognee.json"
        snapshot = "pickup_snapshot.csv"
        (isolated / snapshot).write_bytes((data_dir / snapshot).read_bytes())

        def run(fixtures, *args):
            return subprocess.run(
                [sys.executable, "-c", HARNESS, str(state), "--data-dir", str(fixtures),
                 "--dataset", "fixture-evaluation", *args],
                cwd=repo, env={**os.environ, "COGNEE_API_KEY": "stub-key",
                               "COGNEE_API_URL": "https://cognee.example"},
                capture_output=True, text=True, timeout=10,
            )

        ingest = run(data_dir, "ingest")
        assert ingest.returncode == 0, ingest.stderr
        for case in cases:
            order_id = re.search(r"\bBMS-\d+\b", case["question"])[0]
            result = run(isolated, "review", order_id)
            assert result.returncode == 0, result.stderr
            required, forbidden = CHECKS[case["id"]]
            for text in required:
                assert text in result.stdout, (text, result.stdout, case["expected"])
            for text in forbidden:
                assert text not in result.stdout, (text, result.stdout, case["expected"])
            print(f"PASS {order_id} ({case['id']})")

        remembered = json.loads(state.read_text(encoding="utf-8"))
        note = remembered["docs"].pop("riverside-shift-note.md")
        state.write_text(json.dumps(remembered), encoding="utf-8")
        unavailable = run(isolated, "review", "BMS-104")
        assert unavailable.returncode == 1 and "BMS-SHIFT-RIVERSIDE" in unavailable.stderr
        assert not unavailable.stdout

        remembered["docs"]["riverside-shift-note.md"] = note.replace("OPS-17", "OPS-99")
        state.write_text(json.dumps(remembered), encoding="utf-8")
        changed = run(isolated, "review", "BMS-104")
        assert changed.returncode == 0, changed.stderr
        assert "OPS-99" in changed.stdout and "OPS-17" not in changed.stdout
        print("PASS BMS-104 uses the shift note returned at review time")


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve())
