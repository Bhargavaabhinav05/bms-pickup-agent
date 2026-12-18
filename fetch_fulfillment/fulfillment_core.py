"""Read-only fulfillment workflow shared by the three Fetch.ai agents."""

import re


def parse_request(text, collections):
    if len(text) > 1000:
        raise ValueError("Use a bundled order ID or a short list of fictional items.")
    words = text.upper()
    ids = set(re.findall(r"\b(?:RX|KIT)-[0-9]{3}\b", words))
    sample = re.findall(r"\b((?:DEMO|GEAR)-[A-D])\s*=\s*([1-9][0-9]{0,2})(?![\d.])", words)
    assignments = re.findall(r"\b(?:DEMO|GEAR)-[A-Z0-9]+\s*=", words)
    if len(assignments) != len(sample):
        raise ValueError("Use a supported fictional SKU and a whole quantity from 1 to 999.")
    named = re.search(
        r"\b(?:SAMPLE\s+)?MEDICINES?\s+[A-D](?:\s*(?:,\s*(?:AND\s+)?|\s+AND\s+)"
        r"(?:SAMPLE\s+)?(?:MEDICINES?\s+)?[A-D])*\b",
        words,
    )
    if not sample and named:
        letters = re.findall(r"\b[A-D]\b", named.group())
        sample = [(f"DEMO-{letter}", "1") for letter in letters]
        explicit = re.findall(
            r"\b([0-9]+)\s+(?:UNITS?\s+OF\s+)?(?:SAMPLE\s+)?MEDICINES?\s+([A-D])\b", words,
        )
        quantities = {f"DEMO-{letter}": units for units, letter in explicit}
        sample = [(sku, quantities.get(sku, units)) for sku, units in sample]
        sample.extend((sku, units) for sku, units in quantities.items() if sku not in dict(sample))
        followup = re.search(r"\b(?:NEED|WANT)\s+([0-9]+)\s+(?:UNITS?\s+)?OF\s+(?:THEM|IT|THAT)\b", words)
        if followup:
            if len(sample) != 1 or quantities:
                raise ValueError("Specify the quantity beside each medicine, such as 2 units of medicine A.")
            sample = [(sample[0][0], followup.group(1))]
        if any(not 1 <= int(units) <= 999 for _, units in sample):
            raise ValueError("Use a whole quantity from 1 to 999.")
    profiles = [name for name, data in collections.items()
                if any(order["id"] in ids for order in data["prescriptions"])
                or any(sku in {item["sku"] for item in data["inventory"]} for sku, _ in sample)]
    if len(ids) + bool(sample) > 1 or len(profiles) > 1:
        raise ValueError("Use one order ID or one list of items from a single catalog.")
    if ids or sample:
        if not profiles:
            raise ValueError("Order or SKU not found in the fictional demo catalogs.")
        if len({sku for sku, _ in sample}) != len(sample):
            raise ValueError("Each SKU can appear only once.")
        return {"catalog": profiles[0], "order": next(iter(ids), None),
                "items": dict(sample), "action": "review"}

    if re.search(r"\b(STOCK|REORDER|INVENTORY|SHORTAGE)\b", words):
        catalog = "equipment" if re.search(r"\b(EQUIPMENT|CAMPUS|GEAR)\b", words) else "pharmacy"
        return {"catalog": catalog, "order": None, "items": {}, "action": "stock"}
    raise ValueError("Try 'Review RX-102', 'Review KIT-201', 'DEMO-A=2, DEMO-B=7', or 'Campus equipment stock report'.")


def inspect_stock(request, collections):
    catalog = request["catalog"]
    records = collections[catalog]
    order_id = request["order"]
    if request["items"]:
        order_id = f"{'RX' if catalog == 'pharmacy' else 'KIT'}-SAMPLE"
        allowed = {item["sku"] for item in records["inventory"]}
        if request["items"].keys() - allowed:
            raise ValueError("Use a demo SKU from the selected catalog.")
        lines = [{"sku": sku, "units": int(units)} for sku, units in request["items"].items()]
        order = {"id": order_id, "received": records["as_of"], "status": "open", "lines": lines}
        records = {**records, "prescriptions": [*records["prescriptions"], order]}
    today, inventory, orders, reserved, demand, incoming = snapshot = parse_snapshot(records)
    if order_id and (order_id not in orders or orders[order_id]["status"] != "open"):
        raise ValueError("This sample order is not open for preparation.")
    allocations = ({
        line["sku"]: (line["units"], available, arrival, projected)
        for line, available, arrival, projected in allocate(snapshot, order_id)
    } if order_id else {})
    facts = []
    for sku in allocations or inventory:
        item = inventory[sku]
        free = item["on_hand"] - reserved[sku]
        needed, available, arrival, projected = allocations.get(sku, (0, free, None, free))
        schedule = sorted(incoming[sku])
        facts.append({
            "sku": sku, "name": item["name"], "needed": needed, "available": available,
            "projected": projected, "eta": str(arrival) if arrival else None,
            "minimum": item.get("minimum", records["default_minimum"]),
            "weekly_demand": demand[sku],
            "incoming_units": sum(units for _, units in schedule),
            "next_arrival": str(schedule[0][0]) if schedule else None,
        })
    return {"catalog": catalog, "order": order_id, "as_of": str(today), "facts": facts}


def stock_text(report):
    output = [f"Inventory check | {report['catalog']} | fictional snapshot {report['as_of']}"]
    for row in report["facts"]:
        stock = f"{row['available']}/{row['needed']} available" if report["order"] else f"{row['available']} available"
        line = f"{row['name']} ({row['sku']}): {stock}."
        if row["needed"] > row["available"]:
            line += f" Estimated replenishment: {row['eta'] or 'pending'}."
        output.append(line)
    return "\n".join(output)


def plan(report):
    rows = report["facts"]
    shortages = [row for row in rows if row["available"] < row["needed"]]
    output = [f"Fulfillment plan | {report['order'] or report['catalog'] + ' stock review'}"]
    recipient = "pharmacy inventory staff" if report["catalog"] == "pharmacy" else "equipment desk"
    if shortages:
        label = "Partial availability" if any(row["available"] for row in rows) else "Out of stock"
        dates = [row["eta"] for row in shortages]
        complete = f"{max(dates)}, after staff preparation" if all(dates) else "pending confirmed replenishment"
        output.append(f"Customer update draft: {label}. Earliest estimated complete pickup: {complete}.")
        missing = ", ".join(f"{row['needed'] - row['available']} × {row['sku']}" for row in shortages)
        output.append(f"Staff task draft for {recipient}: Review the shortage of {missing}.")
    elif report["order"]:
        output.append("Customer update draft: All items are available. Staff will confirm the pickup time after preparation.")
        output.append(f"Staff task draft for {recipient}: Prepare the complete order and confirm pickup readiness.")
    for row in rows:
        if row["projected"] <= row["minimum"]:
            coverage = (f" (~{7 * row['projected'] / row['weekly_demand']:.1f} days of coverage)"
                        if row["weekly_demand"] else "")
            target = max(row["minimum"] + 1, row["weekly_demand"])
            # Count units already due against both the shortage and the target.
            shortage = max(0, row["needed"] - row["available"])
            reorder = max(0, target + shortage - row["projected"] - row["incoming_units"])
            output.append(
                f"Low stock {row['sku']}: {row['projected']} free, minimum {row['minimum']}; "
                f"{row['weekly_demand']} units requested over 7 days{coverage}. "
                f"Confirmed incoming: {row['incoming_units']}"
                + (f" (next {row['next_arrival']})" if row["next_arrival"] else "")
                + f". Suggested additional order for staff review: {reorder}."
            )
    if not report["order"] and len(output) == 1:
        output.append("Every item is above its minimum.")
    if report["order"] and report["catalog"] == "pharmacy":
        output.append("Pharmacy staff verify the prescription and approve fulfillment.")
    return "\n".join(output)
