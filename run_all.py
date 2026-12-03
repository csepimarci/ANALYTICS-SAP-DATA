"""
Rebuild everything from scratch:

  1. download the BPI Challenge 2019 event log      (src/download_data.py, ~730 MB, skipped if present)
  2. flatten the XES file into case/event tables     (src/parse_xes.py, ~1 min)
  3. process mining + compliance tests               (src/process_mining.py, ~2 min)  -> docs/data/p2p.js
  4. generate the synthetic SAP accounts-payable data (src/generate_sap_tables.py)     -> data/sap/*.csv
  5. audit tests on the SAP tables                   (src/audit_checks.py)            -> docs/data/audit.js

Then open docs/index.html through a local web server:
  python -m http.server 8000 --directory docs      and browse to http://localhost:8000

Use  python run_all.py --audit-only  to run steps 4-5 alone (no download needed).
"""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
STEPS = ["download_data.py", "parse_xes.py", "process_mining.py", "generate_sap_tables.py", "audit_checks.py"]

if __name__ == "__main__":
    steps = STEPS[3:] if "--audit-only" in sys.argv else STEPS
    for s in steps:
        print(f"\n=== {s} ===")
        subprocess.run([sys.executable, str(ROOT / "src" / s)], check=True)
    print("\nDone. Serve the dashboard with:  python -m http.server 8000 --directory docs")
