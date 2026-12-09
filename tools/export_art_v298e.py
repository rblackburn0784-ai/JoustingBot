"""Export original public PNG assets only; no tokens, saves or private data."""
import argparse
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

from services.asset_distribution import export_pack, AssetError
from services.asset_health import BASE


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--root",type=Path,default=BASE)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--allow-incomplete",action="store_true")
    a = p.parse_args()
    try:
        pin,report = export_pack(a.root,a.output,strict=not a.allow_incomplete)
    except AssetError as exc:
        p.exit(1,str(exc)+"\n")
    print("Manifest SHA-256:",pin)
    print(f"Required art present: {report['present']}/{report['expected']}")
    return 0


if __name__=="__main__":
    raise SystemExit(main())
