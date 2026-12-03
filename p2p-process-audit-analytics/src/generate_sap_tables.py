"""
Generate a SYNTHETIC accounts-payable dataset laid out like SAP ECC / S/4HANA tables.

Nothing here comes from a real company. The point is to have data with SAP's real
table and field names, realistic volumes and distributions, and a set of planted
anomalies with known ground truth, so the audit tests in audit_checks.py can be
measured (how many planted issues they catch, and how many false alarms they raise).

Tables written to data/sap/ (CSV, one file per table):
  LFA1   vendor master (general data)                 LIFNR, NAME1, LAND1, ORT01, ERNAM, ERDAT
  LFBK   vendor bank details                          LIFNR, BANKS, BANKL, BANKN
  PA0009 employee bank details (HR infotype 0009)     PERNR, ENAME, BANKS, BANKL, BANKN
  USR02  users                                        BNAME, USTYP, PERNR
  EKKO   purchase order header                        EBELN, LIFNR, BUKRS, BEDAT, ERNAM
  EKPO   purchase order item                          EBELN, EBELP, MATKL, MENGE, NETPR, NETWR
  BKPF   accounting document header                   BUKRS, BELNR, GJAHR, BLART, BLDAT, BUDAT, CPUDT, CPUTM, USNAM, XBLNR
  BSEG   accounting document line item (vendor line)  BUKRS, BELNR, GJAHR, BUZEI, KOART, LIFNR, SHKZG, WRBTR, EBELN, ZLSPR
  _planted_anomalies.csv  ground truth: which document / vendor got which planted issue

Run:  python src/generate_sap_tables.py   (seeded, so the output is always identical)
"""
from __future__ import annotations

import csv
import random
from datetime import date, datetime, time, timedelta
from pathlib import Path

import numpy as np

SEED = 2019
ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "sap"

N_VENDORS = 420
N_EMPLOYEES = 260
N_AP_CLERKS = 14          # users who post invoices
N_BUYERS = 22             # users who create purchase orders
N_MASTERDATA = 4          # users who maintain vendor master data
N_INVOICES = 12_000
YEAR = 2024
APPROVAL_LIMIT = 10_000   # invoices >= this need a second approval

rng = np.random.default_rng(SEED)
rnd = random.Random(SEED)

CITIES = {
    "DE": ["Frankfurt", "Hamburg", "Munich", "Cologne", "Stuttgart"],
    "NL": ["Amsterdam", "Rotterdam", "Utrecht", "Eindhoven"],
    "HU": ["Budapest", "Debrecen", "Szeged", "Gyor"],
    "AT": ["Vienna", "Graz", "Linz"],
    "PL": ["Warsaw", "Krakow", "Wroclaw"],
    "FR": ["Paris", "Lyon", "Lille"],
}
COUNTRY_W = [0.30, 0.18, 0.20, 0.10, 0.12, 0.10]
NAME_A = ["Nord", "Alpha", "Delta", "Prime", "Vector", "Blue", "Granite", "Orbit", "Summit", "Atlas",
          "Pioneer", "Crest", "Union", "Metro", "Apex", "Harbor", "Quantum", "Linden", "Falcon", "Cobalt"]
NAME_B = ["Logistics", "Chemicals", "Packaging", "Industrial", "Services", "Supplies", "Facility",
          "IT Solutions", "Pigments", "Coatings", "Engineering", "Transport", "Office", "Consulting", "Metals"]
NAME_C = ["GmbH", "B.V.", "Kft.", "S.A.", "Sp. z o.o.", "AG", "Ltd."]
FIRST = ["Anna", "Peter", "Laura", "Tamas", "Eva", "Jan", "Sophie", "Marco", "Kata", "David", "Nina",
         "Lukas", "Zsofia", "Tom", "Ines", "Bence", "Marta", "Felix", "Reka", "Daniel"]
LAST = ["Muller", "Kovacs", "de Vries", "Nowak", "Schmidt", "Nagy", "Bakker", "Weber", "Toth",
        "Fischer", "Janssen", "Horvath", "Wagner", "Szabo", "Visser", "Becker"]
MATKL = ["RAW-CHEM", "PACKAGING", "LOGISTICS", "IT-SERV", "FACILITY", "MRO", "CONSULT", "OFFICE"]


def bank(country: str) -> tuple[str, str, str]:
    return country, f"{rng.integers(10000000, 99999999)}", f"{rng.integers(10**9, 10**10 - 1)}"


def money(x: float) -> float:
    return round(float(x), 2)


def workday_entry(d: date) -> tuple[date, time]:
    """Normal entry: weekday, office hours."""
    while d.weekday() >= 5:
        d += timedelta(days=1)
    h = int(np.clip(rng.normal(12.5, 2.2), 7, 18))
    return d, time(h, int(rng.integers(0, 60)), int(rng.integers(0, 60)))


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    planted: list[dict] = []

    # ---- users ---------------------------------------------------------------------
    employees = []
    for i in range(N_EMPLOYEES):
        pernr = f"{10001 + i:08d}"
        c = rnd.choices(list(CITIES), COUNTRY_W)[0]
        employees.append({"PERNR": pernr, "ENAME": f"{rnd.choice(FIRST)} {rnd.choice(LAST)}",
                          "BANKS": c, "BANKL": bank(c)[1], "BANKN": bank(c)[2]})
    users = []
    roles = (["AP"] * N_AP_CLERKS) + (["BUY"] * N_BUYERS) + (["MD"] * N_MASTERDATA)
    for i, role in enumerate(roles):
        users.append({"BNAME": f"{role}_{i + 1:03d}", "USTYP": "A", "PERNR": employees[i]["PERNR"], "ROLE": role})
    users.append({"BNAME": "BATCH_PAY", "USTYP": "B", "PERNR": "", "ROLE": "BATCH"})
    ap_users = [u["BNAME"] for u in users if u["ROLE"] == "AP"]
    buyers = [u["BNAME"] for u in users if u["ROLE"] == "BUY"]
    md_users = [u["BNAME"] for u in users if u["ROLE"] == "MD"]

    # ---- vendors -------------------------------------------------------------------
    vendors, lfbk = [], []
    for i in range(N_VENDORS):
        c = rnd.choices(list(CITIES), COUNTRY_W)[0]
        lifnr = f"{100000 + i * 7:010d}"
        erdat = date(2018, 1, 1) + timedelta(days=int(rng.integers(0, 365 * 6)))
        vendors.append({"LIFNR": lifnr, "NAME1": f"{rnd.choice(NAME_A)} {rnd.choice(NAME_B)} {rnd.choice(NAME_C)}",
                        "LAND1": c, "ORT01": rnd.choice(CITIES[c]), "ERNAM": rnd.choice(md_users),
                        "ERDAT": min(erdat, date(YEAR, 6, 30)).isoformat()})
        banks, bankl, bankn = bank(c)
        lfbk.append({"LIFNR": lifnr, "BANKS": banks, "BANKL": bankl, "BANKN": bankn})

    # Planted: 3 vendors whose bank account belongs to an employee (classic fictitious-vendor fraud).
    for k, vi in enumerate([37, 211, 388]):
        emp = employees[60 + k * 41]
        lfbk[vi].update({"BANKS": emp["BANKS"], "BANKL": emp["BANKL"], "BANKN": emp["BANKN"]})
        planted.append({"test": "vendor_employee_bank", "key": vendors[vi]["LIFNR"],
                        "detail": f"bank account of employee {emp['PERNR']}"})
    # Planted: 2 vendors created by an AP clerk who also posts their invoices (SoD conflict).
    sod_vendor_idx = [129, 302]
    sod_clerk = {}
    for vi in sod_vendor_idx:
        clerk = rnd.choice(ap_users)
        vendors[vi]["ERNAM"] = clerk
        sod_clerk[vendors[vi]["LIFNR"]] = clerk
        planted.append({"test": "sod_vendor_create_and_post", "key": vendors[vi]["LIFNR"],
                        "detail": f"created and invoiced by {clerk}"})

    # Vendor size follows a heavy-tailed distribution (a few vendors get most invoices).
    weights = rng.pareto(1.3, N_VENDORS) + 0.05
    weights /= weights.sum()
    vend_avg = np.exp(rng.normal(7.2, 1.1, N_VENDORS))  # typical invoice size per vendor

    # ---- purchase orders + invoices --------------------------------------------------
    ekko, ekpo, bkpf, bseg = [], [], [], []
    po_no = 4500000000
    belnr = 5100000000
    start = date(YEAR, 1, 1)

    def new_po(lifnr: str, d: date, amount: float) -> str:
        nonlocal po_no
        po_no += 1
        ebeln = str(po_no)
        ekko.append({"EBELN": ebeln, "LIFNR": lifnr, "BUKRS": "1000", "BEDAT": d.isoformat(), "ERNAM": rnd.choice(buyers)})
        qty = int(rng.integers(1, 50))
        ekpo.append({"EBELN": ebeln, "EBELP": "00010", "MATKL": rnd.choice(MATKL), "MENGE": qty,
                     "NETPR": money(amount / qty), "NETWR": money(amount)})
        return ebeln

    def post_invoice(lifnr: str, amount: float, bldat: date, xblnr: str, ebeln: str = "",
                     user: str | None = None, entry: tuple[date, time] | None = None, block: str = "") -> str:
        nonlocal belnr
        belnr += 1
        doc = str(belnr)
        cpudt, cputm = entry or workday_entry(bldat + timedelta(days=int(rng.integers(1, 12))))
        bkpf.append({"BUKRS": "1000", "BELNR": doc, "GJAHR": YEAR, "BLART": "RE", "BLDAT": bldat.isoformat(),
                     "BUDAT": cpudt.isoformat(), "CPUDT": cpudt.isoformat(), "CPUTM": cputm.strftime("%H:%M:%S"),
                     "USNAM": user or rnd.choice(ap_users), "XBLNR": xblnr})
        bseg.append({"BUKRS": "1000", "BELNR": doc, "GJAHR": YEAR, "BUZEI": "001", "KOART": "K", "LIFNR": lifnr,
                     "SHKZG": "H", "WRBTR": money(amount), "EBELN": ebeln, "ZLSPR": block})
        return doc

    vendor_idx = rng.choice(N_VENDORS, size=N_INVOICES, p=weights)
    ref_counter: dict[str, int] = {}
    normal_docs: list[str] = []
    for vi in vendor_idx:
        v = vendors[vi]
        lifnr = v["LIFNR"]
        # Invoice amounts: log-normal around the vendor's typical size. Real AP amounts follow Benford's law.
        amount = float(np.exp(rng.normal(np.log(vend_avg[vi]), 0.9)))
        amount = min(max(amount, 12.0), 480_000.0)
        bldat = start + timedelta(days=int(rng.integers(0, 350)))
        ref_counter[lifnr] = ref_counter.get(lifnr, 0) + 1
        prefix = rnd.choice(["INV", "RE", "F", "SZ", ""])
        xblnr = f"{prefix}{YEAR % 100}-{ref_counter[lifnr] * 13 + int(vi):05d}"
        has_po = rng.random() < 0.82
        ebeln = new_po(lifnr, bldat - timedelta(days=int(rng.integers(5, 60))), amount) if has_po else ""
        user = sod_clerk.get(lifnr)
        doc = post_invoice(lifnr, amount, bldat, xblnr, ebeln, user=user)
        normal_docs.append(doc)

    # A few legitimate round-amount invoices (rent, retainers) - realistic noise for the round-amount test.
    for _ in range(60):
        vi = int(rng.integers(0, N_VENDORS))
        amt = float(rnd.choice([500, 1000, 1500, 2000, 2500, 5000]))
        post_invoice(vendors[vi]["LIFNR"], amt, start + timedelta(days=int(rng.integers(0, 350))),
                     f"RENT-{int(rng.integers(1, 12)):02d}")

    # A few legitimate weekend postings (month-end close) - noise for the weekend test.
    for _ in range(40):
        vi = int(rng.choice(N_VENDORS, p=weights))
        d = date(YEAR, int(rng.integers(1, 13)), 1) - timedelta(days=1) if rng.random() < 0.5 else start + timedelta(days=int(rng.integers(0, 350)))
        while d.weekday() < 5:
            d += timedelta(days=1)
        post_invoice(vendors[vi]["LIFNR"], float(np.exp(rng.normal(7, 1))), d - timedelta(days=3),
                     f"ME-{int(rng.integers(1000, 9999))}", entry=(d, time(int(rng.integers(9, 16)), 5)))

    # ---- planted anomalies ---------------------------------------------------------------
    # 1) Duplicate invoices: same vendor + amount, reference typed slightly differently, posted again later.
    bseg_by_doc = {r["BELNR"]: r for r in bseg}
    bkpf_by_doc = {r["BELNR"]: r for r in bkpf}
    for doc in rnd.sample(normal_docs, 45):
        h, s = bkpf_by_doc[doc], bseg_by_doc[doc]
        ref = h["XBLNR"]
        variant = rnd.choice([ref, ref.replace("-", ""), ref.lower(), ref.replace("-", "/"), " " + ref, ref + "."])
        bldat = date.fromisoformat(h["BLDAT"]) + timedelta(days=int(rnd.choice([0, 0, 2, 9, 21])))
        dup = post_invoice(s["LIFNR"], s["WRBTR"], bldat, variant, s["EBELN"])
        planted.append({"test": "duplicate_invoice", "key": dup, "detail": f"duplicate of {doc}"})

    # 2) Split invoices: one purchase cut into pieces just below the approval limit, same vendor, same week.
    for _ in range(14):
        vi = int(rng.choice(N_VENDORS, p=weights))
        lifnr = vendors[vi]["LIFNR"]
        d = start + timedelta(days=int(rng.integers(0, 340)))
        user = rnd.choice(ap_users)
        for j in range(int(rng.integers(2, 4))):
            amt = APPROVAL_LIMIT * float(rng.uniform(0.92, 0.995))
            doc = post_invoice(lifnr, amt, d + timedelta(days=j), f"SPL{int(rng.integers(10000, 99999))}", user=user)
            planted.append({"test": "split_below_limit", "key": doc, "detail": f"split purchase at vendor {lifnr}"})

    # 3) Invoices posted at night / weekend by a human user, no PO, round amounts (manual override pattern).
    for _ in range(18):
        vi = int(rng.integers(0, N_VENDORS))
        d = start + timedelta(days=int(rng.integers(0, 350)))
        while d.weekday() != rnd.choice([5, 6]):
            d += timedelta(days=1)
        amt = float(rnd.choice([3000, 4500, 7000, 8000, 9500, 12000, 15000, 25000]))
        doc = post_invoice(vendors[vi]["LIFNR"], amt, d - timedelta(days=2), f"X{int(rng.integers(100, 999))}",
                           entry=(d, time(int(rnd.choice([1, 2, 3, 23, 22])), int(rng.integers(0, 60)))))
        planted.append({"test": "off_hours_round_no_po", "key": doc, "detail": "weekend night, round amount, no PO"})

    # 4) One vendor whose invoice amounts were made up by hand (fails Benford: too many 5-9 leading digits).
    fake_vi = 74
    for _ in range(90):
        amt = float(rng.uniform(5000, 9800))
        doc = post_invoice(vendors[fake_vi]["LIFNR"], amt, start + timedelta(days=int(rng.integers(0, 350))),
                           f"FV-{int(rng.integers(1000, 9999))}")
    planted.append({"test": "benford_vendor", "key": vendors[fake_vi]["LIFNR"], "detail": "amounts invented by hand"})

    # ---- write ----------------------------------------------------------------------------
    def write(name: str, rows: list[dict], fields: list[str] | None = None) -> None:
        fields = fields or list(rows[0].keys())
        with open(OUT / f"{name}.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
            w.writeheader()
            w.writerows(rows)

    bkpf.sort(key=lambda r: r["BELNR"])
    write("LFA1", vendors)
    write("LFBK", lfbk)
    write("PA0009", employees)
    write("USR02", users, ["BNAME", "USTYP", "PERNR"])
    write("EKKO", ekko)
    write("EKPO", ekpo)
    write("BKPF", bkpf)
    write("BSEG", bseg)
    write("_planted_anomalies", planted)
    print(f"vendors={len(vendors)} POs={len(ekko)} invoices={len(bkpf)} planted={len(planted)} -> {OUT}")


if __name__ == "__main__":
    main()
