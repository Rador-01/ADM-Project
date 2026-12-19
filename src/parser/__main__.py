import argparse
import csv
from collections import Counter

from src.parser.heap import parse_file

def show(value):
    return "" if value is None else value


FIELDS = ["page", "lp", "lp_flags", "lp_off", "lp_len", "xmin", "xmax", "status", "id", "secret", "error", "method"]


def main():
    parser = argparse.ArgumentParser(prog="python -m src.parser")
    parser.add_argument("file")
    parser.add_argument("--rows", choices=["all", "deleted", "live"])
    parser.add_argument("--csv")
    args = parser.parse_args()

    pages, records = parse_file(args.file)

    print("page  lsn            lower  upper  special  version  prune_xid  pointers")
    for p in pages:
        print(f"{p['page']:<5} {p['lsn']:<14} {p['lower']:<6} {p['upper']:<6} {p['special']:<8} "
              f"{p['version']:<8} {p['prune_xid']:<10} {p['line_pointers']}  {p.get('error', '')}")

    if args.rows:
        print()
        print("page  lp   flags    off   len  xmin   xmax   method    status     id     secret")
        for r in records:
            if args.rows != "all" and r["status"] != args.rows:
                continue
            print(f"{r['page']:<5} {show(r['lp']):<4} {r['lp_flags']:<8} {r['lp_off']:<5} {show(r['lp_len']):<4} "
                  f"{show(r['xmin']):<6} {show(r['xmax']):<6} {r['method']:<9} {show(r['status']):<10} "
                  f"{show(r['id']):<6} {show(r['secret'])} {show(r['error'])}")

    if args.csv:
        with open(args.csv, "w", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=FIELDS)
            writer.writeheader()
            writer.writerows(records)

    pointer = [r for r in records if r["method"] == "pointer"]
    counts = Counter(r["status"] for r in pointer)
    errors = sum(1 for r in pointer if r["error"])
    residual = Counter(r["status"] for r in records if r["method"] == "residual")
    print()
    print(f"pages: {len(pages)}  pointers: {len(pointer)}  live: {counts['live']}  "
          f"deleted: {counts['deleted']}  no data: {counts['no data']}  errors: {errors}")
    print(f"residual: deleted: {residual['deleted']}  unknown: {residual['unknown']}  "
          f"partial: {residual['partial']}  duplicate: {residual['duplicate']}")


if __name__ == "__main__":
    main()
