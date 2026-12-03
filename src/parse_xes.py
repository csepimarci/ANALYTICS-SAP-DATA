"""
Step 1 - flatten the BPI Challenge 2019 XES event log into two tidy CSV tables.

The XES file is ~730 MB of XML, so it is streamed trace by trace (lxml.iterparse)
instead of being loaded into memory.

  data/processed/cases.csv   one row per purchase-order item (= one case)
  data/processed/events.csv  one row per event (case_id, activity, timestamp, user, value)

Source: van Dongen, B. (2019). BPI Challenge 2019. 4TU.ResearchData.
https://doi.org/10.4121/uuid:d06aff4b-79f0-45e6-8ec8-e19730c248f1  (CC BY 4.0)
"""
from __future__ import annotations

import csv
import sys
import time
from pathlib import Path

from lxml import etree

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw" / "BPI_Challenge_2019.xes"
OUT = ROOT / "data" / "processed"

# XES trace attribute -> our column name
CASE_COLS = {
    "concept:name": "case_id",
    "Purchasing Document": "po",
    "Item": "item",
    "Item Type": "item_type",
    "Item Category": "item_category",
    "GR-Based Inv. Verif.": "gr_based_iv",
    "Goods Receipt": "goods_receipt",
    "Purch. Doc. Category name": "doc_category",
    "Document Type": "doc_type",
    "Company": "company",
    "Vendor": "vendor",
    "Spend classification text": "spend_class",
    "Spend area text": "spend_area",
    "Sub spend area text": "sub_spend_area",
    "Source": "source",
}
EVENT_COLS = ["case_id", "activity", "timestamp", "user", "value"]


def main() -> None:
    if not RAW.exists():
        sys.exit(f"Missing {RAW}. Download it first (see README, 'Get the data').")
    OUT.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    n_cases = n_events = 0

    with open(OUT / "cases.csv", "w", newline="", encoding="utf-8") as fc, \
         open(OUT / "events.csv", "w", newline="", encoding="utf-8") as fe:
        wc = csv.DictWriter(fc, fieldnames=list(CASE_COLS.values()))
        wc.writeheader()
        we = csv.writer(fe)
        we.writerow(EVENT_COLS)

        for _, trace in etree.iterparse(str(RAW), events=("end",), tag="trace", huge_tree=True):
            case = {}
            events = []
            for child in trace:
                if child.tag == "event":
                    ev = {c.get("key"): c.get("value") for c in child}
                    events.append(ev)
                else:
                    key = child.get("key")
                    if key in CASE_COLS:
                        case[CASE_COLS[key]] = child.get("value")
            cid = case.get("case_id", "")
            wc.writerow(case)
            for ev in events:
                we.writerow([cid, ev.get("concept:name"), ev.get("time:timestamp"),
                             ev.get("org:resource") or ev.get("User"), ev.get("Cumulative net worth (EUR)")])
            n_cases += 1
            n_events += len(events)
            # free memory as we go
            trace.clear()
            while trace.getprevious() is not None:
                del trace.getparent()[0]
            if n_cases % 50_000 == 0:
                print(f"  {n_cases:,} cases, {n_events:,} events ({time.time() - t0:.0f} s)")

    print(f"done: {n_cases:,} cases, {n_events:,} events in {time.time() - t0:.0f} s -> {OUT}")


if __name__ == "__main__":
    main()
