"""
Step 2 - process mining and compliance analysis on the real SAP purchase-to-pay event log
(BPI Challenge 2019), using plain pandas.

Reads   data/processed/cases.csv, data/processed/events.csv   (from parse_xes.py)
Writes  docs/data/p2p.js            compact results for the dashboard
        data/processed/case_flags.csv  one row per case with every compliance flag (for drill-down)

What it computes
  * data-quality checks and cleaning (impossible timestamps, empty cases)
  * process map: directly-follows graph (which activity follows which, how often, how long)
  * process variants (distinct paths through the process)
  * compliance tests: 3-way match violations, after-the-fact purchase orders, segregation of duties ...
  * cycle times (order -> goods receipt -> invoice -> payment clearing)
  * automation rate per activity (share done by batch users)
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
PROC = ROOT / "data" / "processed"
WEB = ROOT / "docs" / "data"

VALID_FROM, VALID_TO = pd.Timestamp("2017-01-01", tz="UTC"), pd.Timestamp("2019-03-01", tz="UTC")
CATS = ["3-way match, invoice after GR", "3-way match, invoice before GR", "2-way match", "Consignment"]
CAT_SHORT = {"3-way match, invoice after GR": "3-way, invoice after GR",
             "3-way match, invoice before GR": "3-way, invoice before GR",
             "2-way match": "2-way match", "Consignment": "Consignment"}

A_PO = "Create Purchase Order Item"
A_GR = "Record Goods Receipt"
A_IR = "Record Invoice Receipt"
A_VI = "Vendor creates invoice"
A_CLR = "Clear Invoice"
A_PRICE = "Change Price"
A_QTY = "Change Quantity"
A_BLOCK = "Remove Payment Block"
A_DEL = "Delete Purchase Order Item"


def days(td: pd.Series) -> pd.Series:
    return td.dt.total_seconds() / 86400


def q(s: pd.Series, p: float):
    s = s.dropna()
    return round(float(s.quantile(p)), 1) if len(s) else None


def main() -> None:
    cases = pd.read_csv(PROC / "cases.csv", dtype=str)
    ev = pd.read_csv(PROC / "events.csv", dtype={"case_id": str, "activity": str, "user": str, "value": float})
    ev["timestamp"] = pd.to_datetime(ev["timestamp"], utc=True, format="ISO8601")
    ev["seq"] = np.arange(len(ev))  # file order = recorded order inside a case (keeps ties stable)
    raw_cases, raw_events = len(cases), len(ev)

    # ---------------------------------------------------------------- data quality + cleaning
    bad_ts = ~ev["timestamp"].between(VALID_FROM, VALID_TO)
    bad_case_ids = set(ev.loc[bad_ts, "case_id"])
    dq = {
        "raw_cases": raw_cases, "raw_events": raw_events,
        "events_bad_timestamp": int(bad_ts.sum()),
        "cases_bad_timestamp": len(bad_case_ids),
        "min_timestamp": str(ev["timestamp"].min().date()), "max_timestamp": str(ev["timestamp"].max().date()),
        # identical case + activity + user + value in the same minute: timestamps only have minute
        # resolution, so these are mostly several service-entry or goods-receipt lines booked together.
        # They are real postings and are kept.
        "same_minute_repeats": int(ev.duplicated(["case_id", "activity", "timestamp", "user", "value"]).sum()),
        "same_minute_repeats_top": ev.loc[ev.duplicated(["case_id", "activity", "timestamp", "user", "value"]), "activity"].value_counts().head(1).index[0],
        "events_no_user": int((ev["user"].fillna("NONE") == "NONE").sum()),
    }
    ev = ev[~ev["case_id"].isin(bad_case_ids)].copy()
    cases = cases[~cases["case_id"].isin(bad_case_ids)].copy()
    ev = ev.sort_values(["case_id", "timestamp", "seq"], kind="stable")
    dq["clean_cases"], dq["clean_events"] = len(cases), len(ev)
    print(f"cleaned: {raw_cases:,} -> {len(cases):,} cases, {raw_events:,} -> {len(ev):,} events")

    ev["is_batch"] = ev["user"].fillna("").str.startswith("batch")
    ev["is_human"] = ev["user"].fillna("").str.startswith("user")
    cat_of = cases.set_index("case_id")["item_category"]
    ev["cat"] = ev["case_id"].map(cat_of)

    # ---------------------------------------------------------------- per-case milestones
    first = ev.groupby(["case_id", "activity"])["timestamp"].min().unstack()
    counts = ev.groupby(["case_id", "activity"]).size().unstack(fill_value=0)
    c = cases.set_index("case_id")[["po", "item_category", "spend_area", "company", "vendor", "doc_type", "gr_based_iv"]].copy()
    for a in [A_PO, A_GR, A_IR, A_VI, A_CLR]:
        c["t_" + a] = first[a] if a in first else pd.NaT
    for a in [A_GR, A_IR, A_PRICE, A_QTY, A_BLOCK, A_DEL, A_CLR]:
        c["n_" + a] = counts[a] if a in counts else 0
    c["start"] = ev.groupby("case_id")["timestamp"].min()
    c["end"] = ev.groupby("case_id")["timestamp"].max()
    c["n_events"] = ev.groupby("case_id").size()
    # case value: net worth at PO creation (values are anonymised by a linear transform; 0 stays 0)
    po_val = ev[ev["activity"] == A_PO].groupby("case_id")["value"].first()
    c["value"] = po_val.reindex(c.index).fillna(ev.groupby("case_id")["value"].max())

    # ---------------------------------------------------------------- compliance tests
    three_way = c["item_category"].str.startswith("3-way")
    after_gr = c["item_category"] == "3-way match, invoice after GR"
    t_po, t_gr, t_ir, t_vi, t_clr = (c["t_" + a] for a in [A_PO, A_GR, A_IR, A_VI, A_CLR])

    tests = {}

    def add(tid, name, elig, hit, desc, why):
        tests[tid] = {"id": tid, "name": name, "description": desc, "why": why,
                      "eligible": int(elig.sum()), "cases": int((hit & elig).sum()),
                      "rate": round(float((hit & elig).sum() / max(elig.sum(), 1)), 4),
                      "value": round(float(c.loc[hit & elig, "value"].sum()), 0)}
        c["f_" + tid] = hit & elig
        c["e_" + tid] = elig

    add("ir_before_gr", "Invoice booked before goods were received",
        after_gr & t_ir.notna(),
        t_ir.notna() & (t_gr.isna() | (t_ir < t_gr)),
        "Item category '3-way match, invoice after GR': the invoice receipt is recorded before (or without) a goods receipt.",
        "Breaks the 3-way match control: the company could pay for goods it never received.")
    add("cleared_no_gr", "Invoice paid without any goods receipt",
        three_way & t_clr.notna(),
        t_gr.isna(),
        "3-way match items where the invoice was cleared (paid) but no goods receipt was ever recorded.",
        "Payment without proof of delivery. Highest-risk 3-way-match failure.")
    add("paid_before_gr", "Invoice paid before the goods arrived",
        three_way & t_clr.notna() & t_gr.notna(),
        t_clr < t_gr,
        "3-way match items where the invoice was cleared (paid) before the first goods receipt was recorded.",
        "Paying before delivery removes the company's leverage if goods arrive late, short or damaged.")
    add("po_after_invoice", "Purchase order created after the vendor's invoice",
        t_po.notna() & t_vi.notna(),
        t_vi < t_po,
        "The vendor's invoice is dated before the purchase order item was created (an 'after-the-fact' PO).",
        "Maverick buying: goods were ordered outside the system and the PO was raised afterwards to get the invoice paid.")
    add("price_change", "Price changed after ordering",
        t_po.notna(), c["n_" + A_PRICE] > 0,
        "The purchase order item's price was changed at least once after the order was created.",
        "Price changes after the vendor has quoted are a common route for overpayment and need a reason.")
    add("payment_block", "Payment block had to be removed",
        t_clr.notna(), c["n_" + A_BLOCK] > 0,
        "Cleared invoices where a payment block (usually a price or quantity mismatch) had to be removed by hand.",
        "Each manual unblock is rework and a point where a mismatch can be waved through.")

    # Segregation of duties: one human user both created the PO item and recorded the goods receipt / invoice.
    hum = ev[ev["is_human"]]
    creators = hum[hum["activity"] == A_PO].groupby("case_id")["user"].agg(set)
    receivers = hum[hum["activity"] == A_GR].groupby("case_id")["user"].agg(set)
    invoicers = hum[hum["activity"] == A_IR].groupby("case_id")["user"].agg(set)

    def overlap(a: pd.Series, b: pd.Series) -> pd.Series:
        j = pd.concat([a.rename("a"), b.rename("b")], axis=1).dropna()
        return (j.apply(lambda r: bool(r["a"] & r["b"]), axis=1)).reindex(c.index, fill_value=False)

    has_both_gr = c.index.isin(creators.index) & c.index.isin(receivers.index)
    add("sod_po_gr", "Same person ordered and confirmed receipt",
        pd.Series(has_both_gr, index=c.index), overlap(creators, receivers),
        "One (human) user created the purchase order item and also recorded its goods receipt.",
        "Segregation of duties: the person who orders should not be the one who confirms delivery.")
    has_both_ir = c.index.isin(creators.index) & c.index.isin(invoicers.index)
    add("sod_po_ir", "Same person ordered and booked the invoice",
        pd.Series(has_both_ir, index=c.index), overlap(creators, invoicers),
        "One (human) user created the purchase order item and also recorded the invoice receipt.",
        "Segregation of duties: ordering and invoice verification should be done by different people.")

    # ---------------------------------------------------------------- cycle times
    c["d_po_gr"] = days(t_gr - t_po)
    c["d_gr_ir"] = days(t_ir - t_gr)
    c["d_ir_clr"] = days(t_clr - t_ir)
    c["d_e2e"] = days(t_clr - t_po)
    stages = [("d_po_gr", "Order to goods receipt"), ("d_gr_ir", "Goods receipt to invoice"),
              ("d_ir_clr", "Invoice to payment clearing"), ("d_e2e", "Order to payment (end to end)")]

    def cycle(sub: pd.DataFrame) -> list[dict]:
        out = []
        for col, label in stages:
            s = sub[col][sub[col] >= 0]
            out.append({"stage": label, "n": int(s.notna().sum()), "p25": q(s, .25), "median": q(s, .5),
                        "p75": q(s, .75), "p90": q(s, .9)})
        return out

    e2e = c["d_e2e"][c["d_e2e"] >= 0].dropna()
    bins = [0, 7, 14, 30, 45, 60, 90, 120, 180, 270, 365, 10_000]
    hist = pd.cut(e2e, bins, right=False).value_counts(sort=False)
    e2e_hist = [{"from": int(b.left), "to": int(b.right) if b.right < 10_000 else None, "n": int(v)} for b, v in hist.items()]

    # ---------------------------------------------------------------- process map (directly-follows graph)
    ev["next"] = ev.groupby("case_id")["activity"].shift(-1)
    ev["next_ts"] = ev.groupby("case_id")["timestamp"].shift(-1)
    ev["pos"] = ev.groupby("case_id").cumcount() / ev.groupby("case_id")["activity"].transform("size").clip(lower=2).sub(1)

    def dfg(sub_ev: pd.DataFrame, n_cases: int, top_n: int = 14) -> dict:
        act_cases = sub_ev.groupby("activity")["case_id"].nunique().sort_values(ascending=False)
        keep = list(act_cases.index[:top_n])
        nodes = []
        for a in keep:
            s = sub_ev[sub_ev["activity"] == a]
            nodes.append({"id": a, "events": int(len(s)), "cases": int(act_cases[a]),
                          "case_share": round(float(act_cases[a] / n_cases), 4),
                          "pos": round(float(s["pos"].median()), 3),
                          "batch_share": round(float(s["is_batch"].mean()), 3)})
        nodes.sort(key=lambda n: (n["pos"], -n["cases"]))
        e = sub_ev[sub_ev["next"].notna() & sub_ev["activity"].isin(keep) & sub_ev["next"].isin(keep)]
        e = e.assign(h=(e["next_ts"] - e["timestamp"]).dt.total_seconds() / 3600)
        g = e.groupby(["activity", "next"]).agg(n=("case_id", "size"), median_h=("h", "median")).reset_index()
        g = g[g["n"] >= max(20, 0.002 * n_cases)].sort_values("n", ascending=False)
        start = sub_ev.groupby("case_id")["activity"].first().value_counts()
        end = sub_ev.groupby("case_id")["activity"].last().value_counts()
        return {"cases": n_cases, "nodes": nodes,
                "edges": [{"from": r.activity, "to": r.next, "n": int(r.n), "median_h": round(float(r.median_h), 1)} for r in g.itertuples()],
                "starts": {a: int(start.get(a, 0)) for a in keep}, "ends": {a: int(end.get(a, 0)) for a in keep}}

    maps = {"All": dfg(ev, len(c))}
    for cat in CATS:
        sub = ev[ev["cat"] == cat]
        maps[cat] = dfg(sub, int((c["item_category"] == cat).sum()))

    # ---------------------------------------------------------------- variants (repeats of the same step collapsed)
    collapsed = ev[ev["activity"] != ev.groupby("case_id")["activity"].shift(1)]
    var = collapsed.groupby("case_id")["activity"].agg(lambda s: " > ".join(s))
    c["variant"] = var

    def variants(sub: pd.DataFrame, k: int = 8) -> dict:
        vc = sub["variant"].value_counts()
        out = []
        for v, n in vc.head(k).items():
            m = sub[sub["variant"] == v]
            out.append({"steps": v.split(" > "), "cases": int(n), "share": round(float(n / len(sub)), 4),
                        "median_days": q(days(m["end"] - m["start"]), .5)})
        return {"distinct": int(vc.size), "top": out,
                "top10_share": round(float(vc.head(10).sum() / len(sub)), 4),
                "singleton_share": round(float((vc == 1).sum() / len(sub)), 4)}

    # ---------------------------------------------------------------- breakdowns
    def category_row(cat: str) -> dict:
        sub = c[c["item_category"] == cat]
        return {"category": cat, "label": CAT_SHORT[cat], "cases": int(len(sub)), "share": round(len(sub) / len(c), 4),
                "pos": int(sub["po"].nunique()), "value": round(float(sub["value"].sum()), 0),
                "median_e2e": q(sub["d_e2e"][sub["d_e2e"] >= 0], .5),
                "events_per_case": round(float(sub["n_events"].mean()), 1),
                "flag_cases": {t: int(sub["f_" + t].sum()) for t in tests},
                "flag_eligible": {t: int(sub["e_" + t].sum()) for t in tests},
                "flag_value": {t: round(float(sub.loc[sub["f_" + t], "value"].sum()), 0) for t in tests},
                "variants": variants(sub), "cycle": cycle(sub)}

    c["month"] = c["t_" + A_PO].dt.strftime("%Y-%m")
    months = []
    for m, sub in c[c["month"].between("2018-01", "2018-12")].groupby("month"):
        row = {"month": m, "cases": int(len(sub)), "value": round(float(sub["value"].sum()), 0)}
        for t in ["po_after_invoice", "ir_before_gr", "price_change"]:
            row[t] = int(sub["f_" + t].sum())
        months.append(row)

    spend = []
    for area, sub in c.groupby("spend_area"):
        if len(sub) < 1500:
            continue
        vi_elig = sub["t_" + A_PO].notna() & sub["t_" + A_VI].notna()
        spend.append({"area": area, "cases": int(len(sub)), "value": round(float(sub["value"].sum()), 0),
                      "po_after_invoice_rate": round(float(sub["f_po_after_invoice"].sum() / max(vi_elig.sum(), 1)), 4),
                      "median_e2e": q(sub["d_e2e"][sub["d_e2e"] >= 0], .5)})
    spend.sort(key=lambda r: -r["cases"])

    vend = c.groupby("vendor").agg(cases=("po", "size"), after=("f_po_after_invoice", "sum"), value=("value", "sum"))
    vend_conc = vend.sort_values("cases", ascending=False)
    top_vendor_share = round(float(vend_conc["cases"].head(int(len(vend_conc) * 0.05)).sum() / vend_conc["cases"].sum()), 4)

    auto = ev.groupby("activity").agg(events=("case_id", "size"), batch=("is_batch", "mean"), human=("is_human", "mean"))
    auto = auto[auto["events"] >= 5000].sort_values("events", ascending=False)

    out = {
        "source": {"name": "BPI Challenge 2019", "doi": "10.4121/uuid:d06aff4b-79f0-45e6-8ec8-e19730c248f1",
                   "license": "CC BY 4.0"},
        "summary": {
            "cases": int(len(c)), "pos": int(c["po"].nunique()), "events": int(len(ev)),
            "activities": int(ev["activity"].nunique()), "vendors": int(c["vendor"].nunique()),
            "companies": int(c["company"].nunique()), "spend_areas": int(c["spend_area"].nunique()),
            "users_human": int(ev.loc[ev["is_human"], "user"].nunique()),
            "users_batch": int(ev.loc[ev["is_batch"], "user"].nunique()),
            "value": round(float(c["value"].sum()), 0),
            "batch_event_share": round(float(ev["is_batch"].mean()), 4),
            "median_e2e": q(e2e, .5), "p90_e2e": q(e2e, .9),
            "cleared_share": round(float(t_clr.notna().mean()), 4),
            "top5pct_vendor_case_share": top_vendor_share,
            "from": str(c["start"].min().date()), "to": str(c["end"].max().date()),
        },
        "quality": dq,
        "tests": list(tests.values()),
        "categories": [category_row(cat) for cat in CATS],
        "variants_all": variants(c),
        "maps": maps,
        "cycle_all": cycle(c),
        "e2e_hist": e2e_hist,
        "months": months,
        "spend": spend[:10],
        "automation": [{"activity": a, "events": int(r.events), "batch": round(float(r.batch), 4), "human": round(float(r.human), 4)}
                       for a, r in auto.iterrows()],
    }
    WEB.mkdir(parents=True, exist_ok=True)
    (WEB / "p2p.js").write_text("window.P2P = " + json.dumps(out, separators=(",", ":")) + ";\n", encoding="utf-8")

    flag_cols = [col for col in c.columns if col.startswith("f_")]  # e_ columns (eligibility) are left out
    c[["po", "item_category", "spend_area", "vendor", "value", "d_e2e"] + flag_cols].to_csv(PROC / "case_flags.csv")

    print(json.dumps(out["summary"], indent=1))
    print(json.dumps(dq, indent=1))
    for t in tests.values():
        print(f"  {t['id']:<17} {t['cases']:>7,} / {t['eligible']:>7,}  ({t['rate']:.1%})  value {t['value']:,.0f}")
    for r in out["categories"]:
        print(f"  {r['label']:<26} cases {r['cases']:>7,}  median e2e {r['median_e2e']} d  variants {r['variants']['distinct']:,}")


if __name__ == "__main__":
    main()
