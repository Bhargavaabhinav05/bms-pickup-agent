# BMS Fulfillment Desk on Fetch.ai

BMS extends Tuesday’s prescription inventory prototype into a read-only inventory and fulfillment service. Three independently deployable Fetch.ai uAgents process fictional pharmacy and campus equipment requests. The original Cognee-based CLI remains available.

| Agent | Role | Suggested test prompt |
| --- | --- | --- |
| BMS Fulfillment Desk | Coordinates the two workers and returns stock facts, pickup estimates and staff drafts | Review RX-102 |
| BMS Inventory Check | Checks stock, reservations, order priority and incoming shipments | Review KIT-201 |
| BMS Fulfillment Planner | Turns a stock report into customer and staff drafts and suggests reorder quantities | Campus equipment stock report |

The Desk uses Agent Chat Protocol for user messages and typed uAgents messages for worker requests. Inventory Check reuses the original reservation and cumulative shipment calculations. The demos use a December 15, 2026 snapshot and do not send messages or place orders. Stock rules use a seven-day demand estimate and subtract confirmed incoming units from reorder suggestions.

## Verify locally

From the repository root, with Python 3.10 or later:

```powershell
python -m pip install -r fetch_fulfillment/requirements.txt
python fetch_fulfillment/demo_check.py transcript.json
python tests/evaluate_inventory.py
```

The local demo test starts the three agents in one process, sends ACP messages, and exercises both typed worker exchanges using the uAgents local dispatcher. It writes the actual responses to JSON. The cases cover full availability, partial availability with a second shipment, out of stock, unknown dates, campus equipment pickup, a stock report, and a custom equipment order.

## Try your own requests

```powershell
python fetch_fulfillment/demo_check.py --interactive
python fetch_fulfillment/demo_check.py --ask "Can I get medicine A today? I need 8 of them"
```

Try `Can I get medicine A and B?` or `Can I get 2 units of medicine A and 7 units of medicine B?`. The named items are fictional and default to one unit each. Use `Review RX-104` to see how an unknown restock date affects pickup, and `Pharmacy stock report` to see stock alerts and reorder suggestions. Each request uses the same demo snapshot. Type `quit` to exit. The `--ask` command prints one answer and exits.

## Publish on Agentverse

1. Sign in and create three [Hosted Agents](https://docs.agentverse.ai/documentation/create-agents/hosted-agents) with the names in the table. Copy each agent address.
2. Build the three standalone scripts with your assigned addresses:

   ```powershell
   python fetch_fulfillment/build_agents.py hosted --inventory <inventory-address> --planner <planner-address> --desk <desk-address>
   ```

3. Paste the corresponding script into each agent’s `agent.py` in Build. Start Inventory Check, then Planner, then Desk. The scripts use the Agentverse-managed runtime. No keys or inventory API accounts are needed for the fictional dataset.
4. In each agent profile, complete the [discovery setup](https://docs.agentverse.ai/documentation/agent-discovery/setup-guide), including a description, README, and relevant keywords. Suggested keywords are `inventory`, `order fulfillment`, `pickup`, `replenishment`, and `pharmacy`. Open **Chat with Agent**, enable Agents in ASI:One, and test each sample prompt. Test the Desk with `Review RX-104` to check that unknown dates stay pending. Addresses in local test logs are test identities.
5. On [Crewbase Marketplace](https://hackathons.crewbasecollective.com/marketplace), list each agent with its real address, description, test prompt, and your chosen credit price.

The published agents should receive only fictional orders or demo SKUs. Suggested prompts include `Review RX-101`, `Review RX-102`, `Review RX-104`, `Review KIT-201`, `Campus equipment stock report`, and `DEMO-A=2, DEMO-B=7`.

## Complete the submission

Use the Agent-to-Agent Communication track if it fits your entry. The final-project rule in the event text says to integrate three marketplace creations from three distinct people. Suitable insertion points include updated shipment ETAs at Inventory Check, a pickup-slot lookup at Planner, and a staff notification draft at Desk. Choose integrations that accept fictional data, record each creator and listing, and show their real outputs in the final demo. The current prototype and video cover the three BMS agents and use no marketplace purchases.

[The final submission](https://hackathons.crewbasecollective.com/) requires three published addresses, the purchased creations and their creators, the repository link, and a two-to-three-minute demo video.
