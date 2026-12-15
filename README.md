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

## Run with HotData and AIsa

Create a dedicated demo database in HotData. Set `HOTDATA_WORKSPACE_ID`, `HOTDATA_DATABASE_ID`, and the secret `HOTDATA_API_KEY` in your environment. The seed command replaces only the fixed `bms_demo_pickup_snapshot` table in that database with the bundled fictional CSV. It needs a write-capable key. Reviews and evaluation only need read access after seeding. [HotData setup and authentication](https://www.hotdata.dev/docs/core-concepts)

```powershell
python -m bms_pickup --data-dir $demoData seed-hotdata
python -m bms_pickup --data-dir $demoData review BMS-104 --order-source hotdata
```

With the Cognee documents already ingested and the HotData table seeded, set the secret `AISA_API_KEY` and the text model ID `AISA_MODEL` from your AIsa account. The live evaluation runs the four cases in fresh processes, checks the expected and forbidden output, and asks AIsa to grade each answer against the same case expectations. [AIsa model gateway](https://aisa.one/api/chat-api)

```powershell
python tests/evaluate.py $demoData --live
```

Set `COGNEE_DATASET` for the evaluator if you ingested the documents under a different dataset name.

## Run on Luxor

In Luxor Agent Cloud, connect GitHub and select this repository. Set the GitHub Actions repository variable `BMS_LUXOR_ENABLED` to `true` after the runner is available. Pushes to the hackathon branch and `main` then run the offline suite on Luxor. [Luxor runners setup](https://luxor.ai/docs/runners/quickstart)

For the live run, set `COGNEE_API_KEY`, `HOTDATA_API_KEY`, and `AISA_API_KEY` as GitHub Actions secrets. Set `COGNEE_API_URL`, `HOTDATA_WORKSPACE_ID`, `HOTDATA_DATABASE_ID`, and `AISA_MODEL` as Actions variables. Once the workflow is on the default branch, manually run **BMS evaluation on Luxor** with **live** enabled. The live run reads the existing HotData table and Cognee dataset.
