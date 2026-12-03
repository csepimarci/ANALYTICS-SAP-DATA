"""
Step 3 - audit analytics on the SAP-style accounts-payable tables (data/sap/*.csv).

Each test is the kind an external auditor or forensic team runs on BKPF / BSEG / LFA1 / LFBK
extracts. Because the data is synthetic with planted anomalies (_planted_anomalies.csv),
every test is also scored: how many planted issues it caught (recall) and how much of
what it flagged was a planted issue (precision). Flags that are not planted are not
necessarily wrong - month-end weekend postings or monthly rent at a round amount are
exactly the kind of false positive an auditor has to clear in real life.

Outputs
  data/sap/exceptions.csv  every flagged invoice / vendor with the reason
  docs/data/audit.js       compact results for the dashboard
"""
from __future__ import annotations

import json
import re
from difflib import SequenceMatcher
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
SAP = ROOT / "data" / "sap"
WEB = ROOT / "docs" / "data"
APPROVAL_LIMIT = 10_000
BENFORD = np.log10(1 + 1 / np.arange(1, 10))
MAD_NONCONFORMITY = 0.015  # Nigrini's first-digit threshold for "nonconformity"
CHI2_CRIT = 26.12          # chi-square, 8 degrees of freedom, p = 0.001


def load() -> dict[str, pd.DataFrame]:
    t = {n: pd.read_csv(SAP / f"{n}.csv", dtype=str) for n in
         ["LFA1", "LFBK", "PA0009", "USR02", "EKKO", "BKPF", "BSEG", "_planted_anomalies"]}
    return t


def first_digit(x: pd.Series) -> pd.Series:
    s = x.abs().map(lambda v: f"{v:.6e}"[0])
    return s.astype(int)


def mad(digits: pd.Series) -> tuple[float, list[float], float]:
    """Mean absolute deviation from Benford, observed shares, and the chi-square statistic."""
    counts = digits.value_counts().reindex(range(1, 10), fill_value=0).to_numpy()
    n = counts.sum()
    obs = counts / n
    chi2 = float((((counts - n * BENFORD) ** 2) / (n * BENFORD)).sum())
    return float(np.abs(obs - BENFORD).mean()), [round(float(v), 4) for v in obs], chi2


def main() -> None:
    t = load()
    inv = t["BKPF"].merge(t["BSEG"][["BELNR", "LIFNR", "WRBTR", "EBELN"]], on="BELNR")
    inv["WRBTR"] = inv["WRBTR"].astype(float)
    inv["EBELN"] = inv["EBELN"].fillna("")
    inv["entry"] = pd.to_datetime(inv["CPUDT"] + " " + inv["CPUTM"])
    inv["BLDAT"] = pd.to_datetime(inv["BLDAT"])
    inv = inv.merge(t["LFA1"][["LIFNR", "NAME1", "ERNAM"]], on="LIFNR", how="left")
    planted = t["_planted_anomalies"]
    flags: list[dict] = []          # (BELNR or LIFNR, test)
    tests: list[dict] = []

    def record(test_id, name, tables, desc, keys, unit, planted_ids, value=None):
        keys = list(dict.fromkeys(keys))
        truth = set(planted.loc[planted["test"].isin(planted_ids), "key"]) if planted_ids else set()
        caught = len(truth & set(keys))
        tests.append({
            "id": test_id, "name": name, "tables": tables, "description": desc, "unit": unit,
            "flagged": len(keys),
            "flagged_value": round(float(value), 2) if value is not None else None,
            "planted": len(truth) if planted_ids else None,
            "caught": caught if planted_ids else None,
            "recall": round(caught / len(truth), 3) if truth else None,
            "precision": round(caught / len(keys), 3) if (truth and keys) else None,
        })
        for k in keys:
            flags.append({"key": k, "test": test_id, "unit": unit})

    # 1. Duplicate invoices: same vendor + same amount, and the invoice reference is the same
    #    once case, spaces and punctuation are removed (or very similar and posted within 7 days).
    #    Same-amount pairs alone are common in real AP data, so the reference check is essential.
    #    Scored per pair of documents.
    inv["ref_norm"] = inv["XBLNR"].fillna("").str.upper().map(lambda s: re.sub(r"[^A-Z0-9]", "", s))
    pairs, pair_docs = [], []
    for _, g in inv.groupby(["LIFNR", "WRBTR"]):
        if len(g) < 2:
            continue
        rows = g.sort_values("entry").to_dict("records")
        for i in range(1, len(rows)):
            for j in range(i):
                a, b = rows[j], rows[i]
                same_ref = a["ref_norm"] == b["ref_norm"] and a["ref_norm"] != ""
                similar = (SequenceMatcher(None, a["ref_norm"], b["ref_norm"]).ratio() >= 0.8
                           and abs((a["BLDAT"] - b["BLDAT"]).days) <= 7)
                if same_ref or similar:
                    pairs.append("+".join(sorted([a["BELNR"], b["BELNR"]])))
                    pair_docs.append(b["BELNR"])  # the later entry is the one that should not be paid
    dup_val = inv.loc[inv["BELNR"].isin(pair_docs), "WRBTR"].sum()
    same_amount_pairs = int(sum(len(g) * (len(g) - 1) // 2 for _, g in inv.groupby(["LIFNR", "WRBTR"]) if len(g) > 1))
    pl = planted[planted["test"] == "duplicate_invoice"]
    planted = pd.concat([planted, pd.DataFrame({"test": "duplicate_pair", "key": [
        "+".join(sorted([k, d.replace("duplicate of ", "")])) for k, d in zip(pl["key"], pl["detail"])]})])
    record("duplicate", "Duplicate invoices", "BKPF (XBLNR), BSEG",
           f"Same vendor and amount, and the same invoice reference after removing case, spaces and punctuation "
           f"(or a near-identical reference within 7 days). {same_amount_pairs} invoice pairs share vendor and amount, mostly by coincidence; the reference check separates the real duplicates.",
           pairs, "pairs", ["duplicate_pair"], dup_val)
    for k in pair_docs:
        flags.append({"key": k, "test": "duplicate", "unit": "invoices"})
    flags[:] = [f for f in flags if f["unit"] != "pairs"]

    # 2. Split invoices just below the approval limit.
    near = inv[(inv["WRBTR"] >= 0.9 * APPROVAL_LIMIT) & (inv["WRBTR"] < APPROVAL_LIMIT)].sort_values("BLDAT")
    split_keys = []
    for _, g in near.groupby("LIFNR"):
        d = g["BLDAT"].to_numpy()
        for i, row in enumerate(g.itertuples()):
            if ((np.abs(d - d[i]) <= np.timedelta64(7, "D")).sum()) >= 2:
                split_keys.append(row.BELNR)
    record("split", "Split purchases below approval limit", "BKPF, BSEG",
           f"Two or more invoices from one vendor within 7 days, each between 90% and 100% of the {APPROVAL_LIMIT:,} approval limit.",
           split_keys, "invoices", ["split_below_limit"], inv.loc[inv["BELNR"].isin(split_keys), "WRBTR"].sum())

    # 3. Postings outside business hours by a dialog (human) user.
    human = set(t["USR02"].loc[t["USR02"]["USTYP"] == "A", "BNAME"])
    off = inv[inv["USNAM"].isin(human) & ((inv["entry"].dt.day_of_week >= 5) | (inv["entry"].dt.hour < 6) | (inv["entry"].dt.hour >= 21))]
    record("off_hours", "Manual postings at weekends or at night", "BKPF (CPUDT, CPUTM, USNAM), USR02",
           "Invoices entered by a human user on a Saturday or Sunday, or between 21:00 and 06:00.",
           off["BELNR"].tolist(), "invoices", ["off_hours_round_no_po"], off["WRBTR"].sum())

    # 4. Round amounts (supporting indicator, no ground truth of its own).
    rnd = inv[(inv["WRBTR"] >= 1000) & (inv["WRBTR"] % 500 == 0)]
    record("round", "Round-number amounts", "BSEG (WRBTR)",
           "Invoice amounts of 1,000 or more that are an exact multiple of 500. Legitimate for rent or retainers, suspicious elsewhere.",
           rnd["BELNR"].tolist(), "invoices", None, rnd["WRBTR"].sum())

    # 5. Benford's law per vendor.
    inv["d1"] = first_digit(inv["WRBTR"])
    overall_mad, overall_obs, _ = mad(inv["d1"])
    vend_rows = []
    for lifnr, g in inv.groupby("LIFNR"):
        if len(g) >= 50:
            m, obs, chi2 = mad(g["d1"])
            vend_rows.append({"lifnr": lifnr, "name": g["NAME1"].iloc[0], "n": int(len(g)), "mad": round(m, 4),
                              "chi2": round(chi2, 1), "observed": obs,
                              "flag": bool(m > MAD_NONCONFORMITY and chi2 > CHI2_CRIT)})
    vend_rows.sort(key=lambda r: -r["chi2"])
    benford_flag = [r["lifnr"] for r in vend_rows if r["flag"]]
    record("benford", "Benford's law by vendor", "BSEG (WRBTR)",
           f"Vendors with 50+ invoices whose leading-digit distribution deviates from Benford's law: mean absolute deviation above {MAD_NONCONFORMITY} and a chi-square test significant at p < 0.001.",
           benford_flag, "vendors", ["benford_vendor"], inv.loc[inv["LIFNR"].isin(benford_flag), "WRBTR"].sum())

    # 6. Vendor bank account that belongs to an employee.
    bank = t["LFBK"].merge(t["PA0009"], on=["BANKS", "BANKL", "BANKN"])
    record("bank_match", "Vendor paid into an employee's bank account", "LFBK, PA0009",
           "Vendor bank details (LFBK) identical to an employee's payroll bank details (HR infotype 0009).",
           bank["LIFNR"].tolist(), "vendors", ["vendor_employee_bank"], inv.loc[inv["LIFNR"].isin(bank["LIFNR"]), "WRBTR"].sum())

    # 7. Segregation of duties: the user who created the vendor also posts its invoices.
    sod = inv[inv["ERNAM"] == inv["USNAM"]]
    record("sod", "Same user created the vendor and posted its invoices", "LFA1 (ERNAM), BKPF (USNAM)",
           "Segregation-of-duties conflict: one person can create a supplier and then pay it.",
           sod["LIFNR"].unique().tolist(), "vendors", ["sod_vendor_create_and_post"], sod["WRBTR"].sum())

    # ---- risk score per invoice: count of tests hit (vendor-level tests apply to all its invoices)
    fl = pd.DataFrame(flags)
    inv_flags = fl[fl["unit"] == "invoices"].groupby("key")["test"].apply(list)
    ven_flags = fl[fl["unit"] == "vendors"].groupby("key")["test"].apply(list)
    weights = {"duplicate": 3, "split": 3, "bank_match": 4, "sod": 3, "benford": 2, "off_hours": 2, "round": 1}
    inv["no_po"] = inv["EBELN"] == ""

    def score(r):
        tests_hit = list(inv_flags.get(r.BELNR, [])) + list(ven_flags.get(r.LIFNR, []))
        if r.no_po and tests_hit:
            tests_hit.append("no_po")
        return tests_hit

    inv["tests"] = [score(r) for r in inv.itertuples()]
    inv["score"] = inv["tests"].map(lambda ts: sum(weights.get(x, 1) for x in ts))
    flagged = inv[inv["score"] > 0]
    top = flagged.sort_values(["score", "WRBTR"], ascending=False).head(40)

    # exceptions file for an auditor to work through
    exc = flagged[["BELNR", "LIFNR", "NAME1", "WRBTR", "BLDAT", "CPUDT", "CPUTM", "USNAM", "XBLNR", "EBELN", "score"]].copy()
    exc["tests"] = flagged["tests"].map(lambda ts: ";".join(ts))
    exc.sort_values(["score", "WRBTR"], ascending=False).to_csv(SAP / "exceptions.csv", index=False)

    # entries by weekday x hour (human users)
    h = inv[inv["USNAM"].isin(human)]
    grid = h.groupby([h["entry"].dt.day_of_week, h["entry"].dt.hour]).size()
    heat = [[int(grid.get((d, hr), 0)) for hr in range(24)] for d in range(7)]

    by_month = inv.groupby(inv["entry"].dt.to_period("M")).agg(n=("BELNR", "size"), value=("WRBTR", "sum"))
    flagged_month = flagged.groupby(flagged["entry"].dt.to_period("M")).size()

    out = {
        "summary": {
            "invoices": int(len(inv)), "vendors": int(inv["LIFNR"].nunique()), "value": round(float(inv["WRBTR"].sum()), 2),
            "no_po_share": round(float(inv["no_po"].mean()), 4), "users": len(human),
            "flagged_invoices": int(len(flagged)), "flagged_value": round(float(flagged["WRBTR"].sum()), 2),
            "approval_limit": APPROVAL_LIMIT, "year": int(inv["entry"].dt.year.mode()[0]),
        },
        "tests": tests,
        "benford": {"expected": [round(float(v), 4) for v in BENFORD], "overall": overall_obs, "overall_mad": round(overall_mad, 4),
                    "threshold": MAD_NONCONFORMITY, "vendors": vend_rows[:10], "vendors_tested": len(vend_rows)},
        "heat": heat,
        "months": [{"month": str(p), "invoices": int(r.n), "value": round(float(r.value), 2), "flagged": int(flagged_month.get(p, 0))}
                   for p, r in by_month.iterrows()],
        "top": [{"belnr": r.BELNR, "lifnr": r.LIFNR, "vendor": r.NAME1, "amount": r.WRBTR, "date": r.CPUDT,
                 "time": r.CPUTM, "user": r.USNAM, "ref": r.XBLNR, "po": r.EBELN, "score": int(r.score), "tests": r.tests}
                for r in top.itertuples()],
    }
    WEB.mkdir(parents=True, exist_ok=True)
    (WEB / "audit.js").write_text("window.AUDIT = " + json.dumps(out, separators=(",", ":")) + ";\n", encoding="utf-8")

    print(f"invoices={len(inv)} flagged={len(flagged)} overall Benford MAD={overall_mad:.4f}")
    for x in tests:
        pr = f"  recall {x['recall']:.0%} precision {x['precision']:.0%}" if x["recall"] is not None else ""
        print(f"  {x['id']:<11} flagged {x['flagged']:>4} {x['unit']:<8} planted {x['planted']}  caught {x['caught']}{pr}")


if __name__ == "__main__":
    main()
