"""Build self-contained Agentverse scripts from the BMS allocation code."""

import argparse
import ast
import json
from pathlib import Path
import re

BASE = Path(__file__).resolve().parent
REPO = BASE.parent
ROLES = ("inventory", "planner", "desk")
ADDRESS = re.compile(r"agent1[02-9ac-hj-np-z]{59}")


def build(destination, addresses, local=False):
    destination.mkdir(parents=True, exist_ok=True)
    text = (REPO / "bms_inventory.py").read_text(encoding="utf-8")
    forms = ast.parse(text)
    functions = {"quantity", "sample_prescription", "parse_snapshot", "arrival_for", "allocate"}
    engine = "\n\n\n".join(ast.get_source_segment(text, node) for node in forms.body
                             if isinstance(node, ast.FunctionDef) and node.name in functions)
    pharmacy = json.loads((REPO / "bms-inventory-demo/inventory-snapshot.json").read_text())
    pharmacy["default_minimum"] = 5
    equipment = json.loads((BASE / "equipment.json").read_text())
    prelude = ("from collections import Counter, defaultdict\n"
               "from datetime import date, timedelta\n"
               "import re\n\n"
               "SAMPLE_ID = 'RX-SAMPLE'\n"
               "class ReviewError(ValueError):\n"
               "    pass\n")
    catalogs = repr({"pharmacy": pharmacy, "equipment": equipment})
    template = (BASE / "agent_template.py").read_text(encoding="utf-8")
    core = (BASE / "fulfillment_core.py").read_text(encoding="utf-8")

    for role in ROLES:
        options = {"name": "bms-" + role} if local else {}
        if local:
            options.update(seed="public-demo-only-bms-" + role)
        wrapper = (template.replace("__ROLE__", repr(role))
                   .replace("__CHECK__", repr(addresses.get("inventory", "")))
                   .replace("__PLAN__", repr(addresses.get("planner", ""))))
        header = f"CATALOGS = {catalogs}\nLOCAL_OPTIONS = {options!r}\nDESK_ADDRESS = {addresses.get('desk', '')!r}"
        (destination / f"{role}.py").write_text(
            "\n\n".join([prelude, engine, header, core, wrapper]), encoding="utf-8",
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    for name in ROLES:
        parser.add_argument("--" + name, default="")
    args = parser.parse_args()
    addresses = {name: getattr(args, name) for name in ROLES}
    if any(value and not ADDRESS.fullmatch(value) for value in addresses.values()):
        parser.error("Supply complete Agentverse agent addresses.")
    build(args.destination, addresses)
