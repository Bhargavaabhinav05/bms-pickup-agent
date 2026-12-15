"""Review fictional BMS pickup exceptions with Cognee Cloud memory."""

import argparse
import csv
import json
import os
from pathlib import Path
import re
import sys
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from uuid import uuid4


POLICY = "BMS-PICKUP-POLICY"
SHIFT = "BMS-SHIFT-RIVERSIDE"
DEFAULT_DATASET = "bms-pickup-exceptions"
DOCUMENTS = ("pickup-exception-policy.md", "riverside-shift-note.md")
SNAPSHOT = "pickup_snapshot.csv"


class ReviewError(Exception):
    pass


class NoRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class CogneeCloud:
    def __init__(self, dataset):
        self.dataset = dataset
        self.base_url = os.getenv("COGNEE_API_URL", "").strip().rstrip("/")
        self.api_key = os.getenv("COGNEE_API_KEY", "").strip()
        if not self.base_url or not self.api_key:
            raise ReviewError("Set COGNEE_API_URL and COGNEE_API_KEY in the environment.")
        try:
            url = urlsplit(self.base_url)
            valid = (url.scheme == "https" and url.hostname and not url.username
                     and not url.password and not url.query and not url.fragment
                     and url.path in ("", "/api/v1") and "@" not in url.netloc)
        except ValueError:
            valid = False
        if not valid:
            raise ReviewError("COGNEE_API_URL must be the HTTPS Cognee Cloud base URL.")
        self.base_url = self.base_url.removesuffix("/api/v1")
        self.http = build_opener(NoRedirects())

    def post(self, endpoint, body, content_type, timeout):
        try:
            request = Request(
                f"{self.base_url}/api/v1/{endpoint}", data=body, method="POST",
                headers={"X-Api-Key": self.api_key, "Content-Type": content_type,
                         "Accept": "application/json"},
            )
            with self.http.open(request, timeout=timeout) as response:
                return json.load(response)
        except HTTPError as error:
            raise ReviewError(f"Cognee {endpoint} returned HTTP {error.code}.") from None
        except (URLError, OSError, ValueError):
            raise ReviewError(f"Cognee {endpoint} failed or returned invalid JSON.") from None

    def remember(self, data_dir):
        boundary = uuid4().hex
        parts = []
        for name, value in (("datasetName", self.dataset), ("run_in_background", "false"),
                            ("self_improvement", "false")):
            parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"'
                         f'\r\n\r\n{value}\r\n'.encode())
        for filename in DOCUMENTS:
            header = (f'--{boundary}\r\nContent-Disposition: form-data; name="data"; '
                      f'filename="{filename}"\r\nContent-Type: text/markdown\r\n\r\n')
            parts.extend((header.encode(), (data_dir / filename).read_bytes(), b"\r\n"))
        parts.append(f"--{boundary}--\r\n".encode())
        result = self.post("remember", b"".join(parts),
                           f"multipart/form-data; boundary={boundary}", timeout=300)
        if not isinstance(result, dict) or result.get("status") != "completed":
            raise ReviewError("Cognee did not report completed ingestion.")

    def recall(self, branch):
        query = (f"Pickup policy for a Ready order with a missing reserved bag at {branch}. "
                 "Shelf and reservation checks, stock-discrepancy ticket, other branch "
                 "verification and customer confirmation, and active shift escalation.")
        payload = {"query": query, "datasets": [self.dataset], "search_type": "CHUNKS",
                   "top_k": 15}
        results = self.post("recall", json.dumps(payload).encode(), "application/json", 60)
        if not isinstance(results, list):
            raise ReviewError("Cognee recall returned an unexpected response.")
        passages = []
        for result in results:
            if not isinstance(result, dict):
                continue
            name = result.get("dataset_name") or result.get("datasetName")
            if name and name != self.dataset:
                continue
            if isinstance(result.get("text"), str):
                passages.append(" ".join(result["text"].split()))
        return passages


def source_passage(passages, source):
    matches = {passage for passage in passages if f"Source ID: {source}" in passage}
    if len(matches) != 1:
        raise ReviewError(f"Could not recall a single usable passage for {source}.")
    return matches.pop()


def snapshot_order(data_dir, order_id):
    with (data_dir / SNAPSHOT).open(newline="", encoding="utf-8-sig") as file:
        reader = csv.DictReader(file)
        required = {"order_id", "pickup_branch", "order_status", "reserved_bag_on_shelf",
                    "other_branch", "other_branch_demo_units"}
        if not required.issubset(reader.fieldnames or []):
            raise ReviewError("The snapshot is missing required columns.")
        rows = [row for row in reader if (row["order_id"] or "").strip().upper() == order_id]
    if len(rows) != 1:
        return None
    return {name: (rows[0][name] or "").strip() for name in required}


def review(data_dir, order_id, dataset):
    row = snapshot_order(data_dir, order_id)
    if not row or not row["pickup_branch"] or not row["order_status"] or (
        row["reserved_bag_on_shelf"].casefold() not in {"true", "false"}
    ):
        return [f"{order_id} could not be verified. Provide the correct ID or a verified order record."]

    branch = row["pickup_branch"]
    status = row["order_status"]
    sources = [f"{SNAPSHOT} row {order_id}"]
    if row["reserved_bag_on_shelf"].casefold() == "true":
        return [f"{order_id} at {branch} has its reserved bag on the shelf. "
                "The missing-bag escalation does not apply.", f"Sources: {sources[0]}."]
    if status.casefold() != "ready":
        return [f"{order_id} at {branch} is marked {status}. The Ready-order missing-bag "
                "workflow does not apply. Verify the order status with staff.", f"Sources: {sources[0]}."]

    passages = CogneeCloud(dataset).recall(branch)
    policy = source_passage(passages, POLICY)
    required_rule = re.search(r"staff must (hold handoff, check the pickup shelf and the "
                              r"reservation record, and open a stock-discrepancy ticket)\.", policy)
    if not required_rule:
        raise ReviewError(f"The Ready-order missing-bag rule could not be verified in {POLICY}.")
    sources.insert(0, POLICY)
    lines = [f"{order_id} at {branch} is marked Ready and its reserved bag is missing.",
             required_rule[1].capitalize() + "."]
    draft = f"Stock discrepancy for {order_id} at {branch}. Dashboard Ready, reserved bag missing."

    if branch.casefold() == "riverside":
        shift = source_passage(passages, SHIFT)
        if "Branch: Riverside" not in shift or "Status in the demo snapshot:" not in shift:
            raise ReviewError(f"The shift note's branch or status could not be verified in {SHIFT}.")
        if "Status in the demo snapshot: active until the shift lead closes it" in shift:
            escalation = re.search(r"(notify the Riverside shift lead) and include the reference "
                                   r"([A-Z]+-\d+) in the stock-discrepancy ticket\.", shift)
            if not escalation or "as long as the note is active" not in policy:
                raise ReviewError(f"Could not verify the active escalation in {SHIFT}.")
            notification = escalation[1]
            lines.append(notification[0].upper() + notification[1:] + ".")
            draft += f" Escalation reference {escalation[2]}."
        elif not re.search(r"Status in the demo snapshot: (?:closed|inactive)\b", shift):
            raise ReviewError(f"The shift note's status could not be verified in {SHIFT}.")
        sources.append(SHIFT)

    lines.append(f"Ticket draft for staff review: {draft}")
    other_branch = row["other_branch"]
    units = row["other_branch_demo_units"]
    if other_branch and other_branch.casefold() != branch.casefold() and re.fullmatch(r"[1-9]\d*", units):
        condition = re.search(r"An authorized staff member must verify availability and get customer "
                              r"confirmation before changing the pickup location\.", policy)
        if not condition:
            raise ReviewError(f"Could not verify pickup-location change requirements in {POLICY}.")
        lines.append(f"{other_branch} is a possible option ({units} units in the demo snapshot). "
                     f"{condition[0]}")

    lines.append(f"Sources: {', '.join(sources)}.")
    return lines


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", required=True, type=Path, help="Directory with the demo fixtures")
    parser.add_argument("--dataset", default=DEFAULT_DATASET, help="Cognee Cloud dataset name")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("ingest", help="Remember the two policy documents in Cognee Cloud")
    review_parser = commands.add_parser("review", help="Review one order from the demo snapshot")
    review_parser.add_argument("order_id", help="Order ID, for example BMS-104")
    args = parser.parse_args()

    try:
        if args.command == "ingest":
            CogneeCloud(args.dataset).remember(args.data_dir)
            print(f"Ingested {len(DOCUMENTS)} documents into {args.dataset}.")
        else:
            print("\n".join(review(args.data_dir, args.order_id.strip().upper(), args.dataset)))
    except ReviewError as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    except (OSError, UnicodeError, csv.Error):
        print("Error: Could not read the demo files. Check --data-dir and the fixture formats.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
