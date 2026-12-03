"""
Download the BPI Challenge 2019 event log (~730 MB) into data/raw/ and verify its checksum.

Source: van Dongen, B. (2019). BPI Challenge 2019. 4TU.ResearchData. CC BY 4.0.
https://doi.org/10.4121/uuid:d06aff4b-79f0-45e6-8ec8-e19730c248f1
"""
from __future__ import annotations

import hashlib
import sys
import urllib.request
from pathlib import Path

URL = "https://data.4tu.nl/file/35ed7122-966a-484e-a0e1-749b64e3366d/864493d1-3a58-47f6-ad6f-27f95f995828"
MD5 = "4eb909242351193a61e1c15b9c3cc814"
SIZE = 728_558_522
DEST = Path(__file__).resolve().parents[1] / "data" / "raw" / "BPI_Challenge_2019.xes"


def md5(path: Path) -> str:
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> None:
    DEST.parent.mkdir(parents=True, exist_ok=True)
    if DEST.exists() and DEST.stat().st_size == SIZE and md5(DEST) == MD5:
        print(f"already downloaded: {DEST}")
        return
    print(f"downloading {SIZE / 1e6:.0f} MB from 4TU.ResearchData ...")

    def progress(blocks: int, block_size: int, total: int) -> None:
        done = min(blocks * block_size, total or SIZE)
        sys.stdout.write(f"\r  {done / 1e6:6.0f} / {(total or SIZE) / 1e6:.0f} MB")
        sys.stdout.flush()

    urllib.request.urlretrieve(URL, DEST, progress)
    print()
    if md5(DEST) != MD5:
        sys.exit("checksum mismatch: the download is incomplete or corrupted, please run again")
    print(f"ok: {DEST}")


if __name__ == "__main__":
    main()
