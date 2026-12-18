"""Review fictional prescriptions and flag low stock for BMS staff."""

import argparse
from collections import Counter, defaultdict
from datetime import date, timedelta
import json
from pathlib import Path
import re
import sys

from bms_pickup import CogneeCloud, ReviewError, source_passage


FIXTURES = Path(__file__).resolve().parent / "bms-inventory-demo"
DATASET = "bms-prescription-inventory"
DOCUMENTS = ("prescription-fulfillment-policy.md", "low-stock-policy.md")
PRESCRIPTION_POLICY = "BMS-PRESCRIPTION-FULFILLMENT"
STOCK_POLICY = "BMS-LOW-STOCK"
SNAPSHOT = "inventory-snapshot.json"
SAMPLE_ID = "RX-SAMPLE"


def quantity(value, minimum=0):
    if type(value) is not int or value < minimum:
        raise ValueError("Quantity must be a whole number in range.")
    return value


def sample_prescription(specification, today, inventory):
    lines = []
    seen = set()
    for entry in specification.split(","):
        match = re.fullmatch(r"(DEMO-[A-D])=([1-9][0-9]{0,2})", entry.strip().upper())
        if not match:
            raise ReviewError("Enter sample items as DEMO-A=2,DEMO-B=7 with 1 to 999 units per item.")
        sku, units = match.groups()
        if sku not in inventory or sku in seen:
            raise ReviewError("Each sample medicine must exist in the snapshot and appear once.")
        seen.add(sku)
        lines.append({"sku": sku, "units": int(units)})
    return {"id": SAMPLE_ID, "received": today.isoformat(), "status": "open", "lines": lines}


def read_snapshot(data_dir, sample_items=None):
    records = json.loads((data_dir / SNAPSHOT).read_text(encoding="utf-8-sig"))
    return parse_snapshot(records, sample_items)


def parse_snapshot(records, sample_items=None):
    today = date.fromisoformat(records["as_of"])
    inventory = {}
    for item in records["inventory"]:
        sku = item["sku"]
        if not isinstance(sku, str) or not sku or sku in inventory or not item["name"]:
            raise ValueError("Inventory SKU and name must be present and unique by SKU.")
        quantity(item["on_hand"])
        if "minimum" in item:
            quantity(item["minimum"])
        inventory[sku] = item

    orders = list(records["prescriptions"])
    if sample_items is not None:
        orders.append(sample_prescription(sample_items, today, inventory))

    prescriptions = {}
    reserved = Counter()
    weekly_demand = Counter()
    week_start = today - timedelta(days=6)
    for prescription in orders:
        order_id = prescription["id"]
        received = date.fromisoformat(prescription["received"])
        status = prescription["status"]
        if (not order_id or order_id in prescriptions or received > today
                or status not in {"open", "fulfilled", "unfilled"} or not prescription["lines"]):
            raise ValueError("Prescription ID, date, status, or lines are invalid.")
        prescriptions[order_id] = prescription
        seen = set()
        for line in prescription["lines"]:
            sku = line["sku"]
            units = quantity(line["units"], 1)
            committed = quantity(line.get("reserved", 0))
            if sku not in inventory or sku in seen or committed > units:
                raise ValueError("Prescription item or reservation is invalid.")
            seen.add(sku)
            if received >= week_start:
                weekly_demand[sku] += units
            if status == "open":
                reserved[sku] += committed

    if any(units > inventory[sku]["on_hand"] for sku, units in reserved.items()):
        raise ValueError("Open reservations exceed the stock snapshot.")

    incoming = defaultdict(list)
    for shipment in records["confirmed_incoming"]:
        sku = shipment["sku"]
        eta = date.fromisoformat(shipment["estimated_arrival"])
        if sku not in inventory:
            raise ValueError("Incoming shipment SKU is absent from inventory.")
        units = quantity(shipment["units"], 1)
        if eta >= today:
            incoming[sku].append((eta, units))
    return today, inventory, prescriptions, reserved, weekly_demand, incoming


def policy_value(passage, label):
    match = re.search(rf"\b{re.escape(label)}: ([^.]+)\.", passage)
    if not match:
        raise ReviewError(f"Cognee did not return a usable {label.lower()} rule.")
    return match[1]


def restock_policy(cloud):
    passages = cloud.recall_documents(
        "BMS prescription availability and customer status, incoming shipment estimates, "
        "default low-stock minimum available units and staff alert recipient."
    )
    stock = source_passage(passages, STOCK_POLICY)
    minimum = policy_value(stock, "Default minimum available")
    if not minimum.isascii() or not minimum.isdecimal():
        raise ReviewError("Cognee returned an invalid minimum stock threshold.")
    return passages, int(minimum), policy_value(stock, "Alert recipient")


def arrival_for(shortage, shipments):
    for arrival, units in sorted(shipments):
        shortage -= units
        if shortage <= 0:
            return arrival
    return None


def allocate(snapshot, order_id):
    """Yield stock, cumulative replenishment ETA, and projected free stock per line."""
    _, inventory, orders, reserved, _, incoming = snapshot
    order = orders[order_id]
    priority = (date.fromisoformat(order["received"]), order_id)
    prior_demand = Counter()
    for other_id, other in orders.items():
        if other["status"] == "open" and (date.fromisoformat(other["received"]), other_id) < priority:
            for line in other["lines"]:
                prior_demand[line["sku"]] += line["units"] - line.get("reserved", 0)

    for line in order["lines"]:
        sku, units = line["sku"], line["units"]
        own_reservation = line.get("reserved", 0)
        free_stock = inventory[sku]["on_hand"] - reserved[sku]
        available = min(units, max(0, free_stock - prior_demand[sku]) + own_reservation)
        arrival = None
        if available < units:
            shortage_ahead = max(0, prior_demand[sku] - free_stock)
            arrival = arrival_for(units - available + shortage_ahead, incoming[sku])
        yield line, available, arrival, free_stock - (available - own_reservation)


def stock_line(item, available, demand, minimum, recipient, shipments):
    threshold = item.get("minimum", minimum)
    message = (f"{item['name']}: {available} available, {demand} requested in prescriptions "
               f"in the last 7 days, minimum {threshold}.")
    if demand:
        message += f" Estimated stock coverage: {available * 7 / demand:.1f} days at that demand."
    if available <= threshold:
        message += f" Restock alert for {recipient}."
        if shipments:
            arrival, _ = min(shipments)
            message += f" Next confirmed shipment is estimated for {arrival}; check before reordering."
    return message


def stock_report(snapshot, cloud):
    today, inventory, _, reserved, demand, incoming = snapshot
    _, minimum, recipient = restock_policy(cloud)
    lines = [f"BMS inventory as of {today}"]
    for sku, item in inventory.items():
        lines.append(stock_line(item, item["on_hand"] - reserved[sku], demand[sku],
                                minimum, recipient, incoming[sku]))
    lines.append(f"Sources: {STOCK_POLICY}, {SNAPSHOT}.")
    return lines


def review(snapshot, order_id, cloud):
    _, inventory, prescriptions, reserved, demand, incoming = snapshot
    prescription = prescriptions.get(order_id)
    if not prescription:
        raise ReviewError(f"Prescription {order_id} could not be verified.")
    if prescription["status"] != "open":
        raise ReviewError(f"Prescription {order_id} is not open for preparation.")

    passages, minimum, recipient = restock_policy(cloud)
    fulfillment = source_passage(passages, PRESCRIPTION_POLICY)
    total_available = 0
    missing_dates = []
    items = []
    alerts = []
    shortages = []
    for line, available, arrival, projected in allocate(snapshot, order_id):
        sku, units = line["sku"], line["units"]
        item = inventory[sku]
        total_available += available
        message = f"{item['name']}: {available} of {units} available."
        if available < units:
            shortages.append(f"{item['name']} ({units - available} units)")
            missing_dates.append(arrival)
            message += (f" Estimated restock: {arrival}." if arrival else
                        " " + policy_value(fulfillment, "Unknown restock date") + ".")
        items.append(message)
        if projected <= item.get("minimum", minimum):
            alerts.append(stock_line(item, projected, demand[sku], minimum, recipient, incoming[sku]))

    if not missing_dates:
        label = "All available"
    elif total_available:
        label = "Partially available"
    else:
        label = "None available"
    lines = [f"Prescription {order_id}", f"Customer update: {policy_value(fulfillment, label)}.", *items]
    if missing_dates:
        if all(missing_dates):
            lines.append(f"Estimated earliest complete pickup: {max(missing_dates)}, after staff preparation.")
        else:
            lines.append("Estimated earliest complete pickup: pending.")
        lines.append(f"Staff shortage notice for {recipient}: {', '.join(shortages)}.")
    else:
        lines.append("Staff preparation: Prepare the full order, then confirm pickup readiness.")
    if alerts:
        lines.extend(["Staff alerts (stock available after preparing this order):", *alerts])
    lines.append(f"Sources: {PRESCRIPTION_POLICY}, {STOCK_POLICY}, {SNAPSHOT}.")
    return lines


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=FIXTURES)
    parser.add_argument("--dataset", default=DATASET)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("ingest", help="Store the two demo policies in Cognee Cloud")
    commands.add_parser("stock", help="Summarize current stock, demand, and low-stock alerts")
    review_parser = commands.add_parser("review", help="Check a fictional prescription")
    review_parser.add_argument("prescription_id")
    sample_parser = commands.add_parser("review-sample", help="Check a new fictional prescription")
    sample_parser.add_argument("items", help="Sample quantities, for example DEMO-A=2,DEMO-B=7")
    args = parser.parse_args()
    try:
        cloud = CogneeCloud(args.dataset)
        if args.command == "ingest":
            cloud.remember(args.data_dir, DOCUMENTS)
            print(f"Ingested {len(DOCUMENTS)} policies into {args.dataset}.")
        else:
            snapshot = read_snapshot(args.data_dir, getattr(args, "items", None))
            if args.command == "stock":
                lines = stock_report(snapshot, cloud)
            else:
                order_id = SAMPLE_ID if args.command == "review-sample" else args.prescription_id.strip().upper()
                lines = review(snapshot, order_id, cloud)
            print("\n".join(lines))
    except ReviewError as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    except (KeyError, OSError, TypeError, ValueError):
        print("Error: demo data could not be read or contains an invalid inventory record.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
