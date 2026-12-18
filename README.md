# BMS Prescription Inventory Agent

[Fetch.ai hackathon build and Agentverse setup](fetch_fulfillment/README.md)

BMS checks each fictional prescription against available store stock. It gives staff a preparation queue decision and drafts a customer update with estimated restock or complete-pickup dates. It also drafts low-stock alerts for staff.

- **All items available:** staff can start preparing the order. Staff confirm readiness after packing.
- **Some stock available:** the customer draft lists units available and estimated restock dates for shortages.
- **Nothing available:** the customer draft shows the earliest estimated complete pickup date when confirmed shipments cover every shortage. Otherwise, the date is pending.
- **Low stock:** staff see available units, their minimum stock level, how many units patients requested in the last seven days of prescriptions, estimated days of coverage at that demand, and the next confirmed shipment when one exists. Recent unfilled prescriptions count toward demand. Units set aside for open prescriptions are subtracted from physical stock.

The bundled inventory and prescriptions are fictional. Messages and alerts are printed for review. Cognee provides the fulfillment wording, default minimum, and staff alert recipient. Order quantities, reservations, and shipment dates come from the inventory snapshot.

## Run with Cognee Cloud

Set the process environment variables `COGNEE_API_URL` and `COGNEE_API_KEY` privately in PowerShell. From the repository, run:

```powershell
python -m bms_inventory ingest
python -m bms_inventory review RX-102
python -m bms_inventory stock
```

Run ingestion once to load the two new policies into the `bms-prescription-inventory` dataset. Each review reads the JSON inventory snapshot and recalls the policies from Cognee in a fresh Python process.

| Fixture | Expected outcome |
| --- | --- |
| RX-101 | All units available for staff to prepare, including the units reserved for this prescription |
| RX-102 | Partial availability, with enough units expected from the second incoming shipment |
| RX-103 | Nothing currently available, with an estimated complete pickup date from a confirmed shipment |
| RX-104 | Partial availability with a restock date pending for one medicine |
| Stock report | Low-stock alerts reflect open reservations and weekly prescription demand, including unfilled requests |

## Run the local evaluation

```powershell
python tests/evaluate_inventory.py
```

The test uses a local Cognee API stub. It runs the four reviews in fresh processes and verifies that a recalled threshold change changes the low-stock alert.

## Run the live four-case evaluation

Ingest the two demo policies first. Set the secret `AISA_API_KEY` and the chat model ID `AISA_MODEL` as process environment variables. The evaluation runs a fresh Cognee review for each prescription and sends AIsa only the fictional case, expected behavior, and resulting draft. [AIsa trial-ready model](https://aisa.one/models/qwen3.7-flash-2026-07-15)

```powershell
python tests/evaluate_inventory.py --live
```

The December 15 live run passed RX-101, RX-102, RX-103, and RX-104. Each review recalled the fulfillment and stock policies from Cognee Cloud, and AIsa graded each draft with `qwen3.7-flash-2026-07-15`. RX-102 demonstrated that an incoming shipment can restore some stock before it supplies enough to fill the full prescription. RX-104 left the complete pickup date pending because one shortage had no confirmed restock date.

## Run the Python cases on GitHub

To run the agent for a single prescription, open **Actions → Review a sample prescription → Run workflow** on `main`. Pick a bundled prescription such as `RX-102`, or enter `DEMO-A=2,DEMO-B=7` in **sample_items** to check a new fictional prescription. The new prescription takes its place after the existing orders for that day and exists only for that run. Open the run summary for the customer draft, pickup estimate, and staff alerts. Use sample medicines and quantities only. The review uses the repository's Cognee credentials and previously ingested policies.

[Hackathon project summary and live demo](DEMO.md)

Open **Actions → Prescription inventory evaluation → Run workflow** on `main`. The default run executes the four local cases on a GitHub-hosted Python runner.

To also run the live cases, add `COGNEE_API_KEY` and `AISA_API_KEY` as repository Actions secrets and `COGNEE_API_URL` as an Actions variable. Enable **live** when starting the workflow. It reads the two policies already stored in the `bms-prescription-inventory` dataset and uses the trial-ready Qwen model by default. The optional `AISA_MODEL` Actions variable selects a different model. [GitHub Actions secrets](https://docs.github.com/en/actions/how-tos/write-workflows/choose-what-workflows-do/use-secrets)
