import argparse

from database.db import connect
from src.parser.heap import LP_NAMES, parse_file


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("file")
    args = parser.parse_args()

    pages, records = parse_file(args.file)
    records = [r for r in records if r["method"] == "pointer"]
    errors = []

    with connect() as conn:
        for p in pages:
            expected = conn.execute(
                "SELECT lower, upper, special, prune_xid::text::bigint FROM page_header(get_raw_page('secrets', %s))",
                (p["page"],),
            ).fetchone()
            if tuple(expected) != (p["lower"], p["upper"], p["special"], p["prune_xid"]):
                errors.append(("page", p["page"]))

        for r in records:
            off, flags, length, xmin, xmax = conn.execute(
                "SELECT lp_off, lp_flags, lp_len, t_xmin::text::bigint, t_xmax::text::bigint "
                "FROM heap_page_items(get_raw_page('secrets', %s)) WHERE lp = %s",
                (r["page"], r["lp"]),
            ).fetchone()
            if (off, LP_NAMES[flags], length, xmin, xmax) != (r["lp_off"], r["lp_flags"], r["lp_len"], r["xmin"], r["xmax"]):
                errors.append(("row", r["page"], r["lp"]))

    print(f"checked {len(pages)} pages and {len(records)} rows against pageinspect, {len(errors)} mismatches")
    for e in errors[:10]:
        print("mismatch:", e)


if __name__ == "__main__":
    main()
