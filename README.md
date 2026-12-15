# BMS Pickup Exception Agent

This Python CLI reviews fictional pickup orders. It verifies the order and bag status against the local CSV and recalls the relevant policy and shift note from Cognee Cloud when a Ready order is missing its bag. It prints staff guidance, a ticket draft for review, and source IDs. It has no order or ticket system integration.

## Run the demo

Use Python 3.10 or later. The CLI uses the standard library. Inject `COGNEE_API_URL` and `COGNEE_API_KEY` into your shell environment through your secret manager. The API URL and key are available on the Cognee Cloud API Keys page. [Cognee Cloud API reference](https://docs.cognee.ai/api-reference/introduction)

Run these commands from the repo in PowerShell. The repository includes the fictional demo documents, order snapshot, and evaluation cases.

```powershell
$demoData = '.\bms-demo-data'
python -m bms_pickup --data-dir $demoData ingest
python -m bms_pickup --data-dir $demoData review BMS-104
```

Ingestion uploads `pickup-exception-policy.md` and `riverside-shift-note.md` and waits for processing. Review reads `pickup_snapshot.csv` locally and checks Cognee for remembered passages in a new Python process. Use the same `--dataset NAME` on both commands to override `bms-pickup-exceptions`. Use a new dataset name for a revised set of demo documents.

For BMS-104, expect a handoff hold and shelf and reservation checks, a draft stock-discrepancy ticket with OPS-17, and a recommendation to notify the Riverside shift lead. Lakeside is a possible option after an authorized staff member verifies availability and obtains customer confirmation. The review cites both recalled documents and snapshot row BMS-104.

The CLI recognizes the supplied demo policy language and shift-note format. If a required passage is missing, ambiguous, or unrecognized, it exits with an error so staff can verify the policy before proceeding.

## Run the fixture evaluation

```powershell
python tests/evaluate.py $demoData
```

The evaluation launches a fresh Python process for each case in `evaluation-cases.json`. It uses a local Cognee API stub and covers ingestion, runtime recall, the branch scoping, and the missing-record response. Use the demo commands above to check live Cognee Cloud behavior.
