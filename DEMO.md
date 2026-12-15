# BMS Prescription Inventory Agent

## Project summary

**Track 7 · Open Innovation**

Pharmacy staff need to know which prescriptions they can prepare, what to tell customers about shortages, and which medicines to restock. BMS checks requested quantities against available stock, accounts for open orders and confirmed shipments, and drafts updates for customers and staff. It estimates days of stock from the last seven days of prescription demand, including unfilled prescriptions.

The prototype uses a fictional [inventory and prescription snapshot](bms-inventory-demo/inventory-snapshot.json). Two separate sources live in Cognee's `bms-prescription-inventory` dataset: the [prescription fulfillment policy](bms-inventory-demo/prescription-fulfillment-policy.md) and the [low-stock policy](bms-inventory-demo/low-stock-policy.md). Every review recalls the policy wording, default threshold, and alert recipient at runtime. Each GitHub run starts a fresh runner and reuses the policies stored earlier. The code requires both recalled policy sources to review a prescription. The prototype prints drafts for staff review.

Entire links Codex sessions to commits in the mirrored repository. Use the published [verification commit](https://github.com/Bhargavaabhinav05/bms-pickup-agent/commit/bc2d121) and checkpoint `01M9XW0XM3FD9M6MFVWDARXYEA` to show how the team checked and documented its fulfillment decisions. The [live GitHub evaluation](https://github.com/Bhargavaabhinav05/bms-pickup-agent/actions/runs/49667416743/job/152982119356) records four passing cases with Cognee and AIsa.

## Live demo script

1. **Explain the problem · 20 seconds.** “The store needs to know what it can prepare today, when it can complete a partial prescription, and when it should restock. This demo uses fictional medicines and orders.”
2. **Review RX-102 · 45 seconds.** Open [Review a sample prescription](https://github.com/Bhargavaabhinav05/bms-pickup-agent/actions/workflows/prescription-review.yml), choose `RX-102` on `main`, and run it. In the run summary, point out that Medicine B has four of seven units available. The first incoming shipment adds two units, so the order needs the second shipment to reach seven. The estimated complete pickup date is December 17 in the fictional snapshot, after staff preparation. Show the staff alert and 17 units requested over the prior seven days.
3. **Show memory across a fresh start · 30 seconds.** Start a separate run for `RX-104` without ingesting policies again. Point to the source citations and the pending pickup date. The new runner recalls both stored policies, and the agent applies them to a different order with an unknown restock date. If the runner is taking time, show the finished [live evaluation log](https://github.com/Bhargavaabhinav05/bms-pickup-agent/actions/runs/49667416743/job/152982119356) while it starts.
4. **Show Entire · 30 seconds.** Open checkpoint `01M9XW0XM3FD9M6MFVWDARXYEA` using `entire checkpoint explain 01M9XW0XM3FD9M6MFVWDARXYEA` in the mirror. Show the four-case verification and the linked README change. Pair it with the [implementation commit](https://github.com/Bhargavaabhinav05/bms-pickup-agent/commit/8527401): RX-102 waits for enough cumulative inbound units, while RX-104 shows a pending date when confirmed shipments cannot cover a line. Explain how these cases confirmed the pickup-date behavior before it was documented.

For a new sample from the audience, enter `DEMO-A=2,DEMO-B=7` in **sample_items**. It runs as RX-SAMPLE behind the existing orders. Expect two units of A now, with all seven of B queued behind older demand.
