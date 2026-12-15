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

The offline evaluation launches a fresh Python process for each case in `evaluation-cases.json`. It covers both order sources, uses stubs for Cognee and HotData, and checks how the AIsa evaluator handles its verdict. Use the demo commands above to check live Cognee Cloud behavior.

## Optional HotData demo

Create a dedicated demo database in HotData. Set `HOTDATA_WORKSPACE_ID`, `HOTDATA_DATABASE_ID`, and the secret `HOTDATA_API_KEY` in your environment. The seed command replaces only the fixed `bms_demo_pickup_snapshot` table in that database with the bundled fictional CSV. It needs a write-capable key. Reviews only need read access after seeding. [HotData setup and authentication](https://www.hotdata.dev/docs/core-concepts)

```powershell
python -m bms_pickup --data-dir $demoData seed-hotdata
python -m bms_pickup --data-dir $demoData review BMS-104 --order-source hotdata
```

## Run the live AIsa evaluation

With the Cognee documents already ingested, set `COGNEE_API_URL` and `COGNEE_API_KEY` as for the demo above. Also set the secret `AISA_API_KEY` and a chat model ID available to your account as `AISA_MODEL`, for example `qwen3.7-flash-2026-07-15`. The local evaluation reads orders from the bundled CSV, runs each case in a fresh process, checks the output, and sends only the fictional question, expected behavior, and resulting review to AIsa for a second verdict. [AIsa trial-ready model](https://aisa.one/models/qwen3.7-flash-2026-07-15)

```powershell
python tests/evaluate.py $demoData --live
```

Set `COGNEE_DATASET` for the evaluator if you ingested the documents under a different dataset name.

The December 15 live evaluation passed all four cases with AIsa model `qwen3.7-flash-2026-07-15`. Each case ran in a fresh Python process. BMS-104 and BMS-105 recalled policy from Cognee Cloud. BMS-106 and BMS-999 were resolved from the bundled CSV because their conditions did not require a policy lookup. AIsa graded all four answers.
