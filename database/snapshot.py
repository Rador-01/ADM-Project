import argparse
import hashlib
import json
import subprocess
from datetime import datetime
from pathlib import Path

from database.db import connect

ROOT = Path(__file__).resolve().parent.parent
CONTAINER = "t1-postgres"
DATA_DIR = "/var/lib/postgresql/data"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("name")
    args = parser.parse_args()

    with connect() as conn:
        conn.autocommit = True
        path, relfilenode, size = conn.execute(
            "SELECT pg_relation_filepath(oid), relfilenode, pg_relation_size(oid) FROM pg_class WHERE relname = 'secrets'"
        ).fetchone()
        conn.execute("CHECKPOINT")

    out_dir = ROOT / "snapshots"
    out_dir.mkdir(exist_ok=True)
    heap = out_dir / f"{args.name}.heap"
    subprocess.run(["docker", "cp", f"{CONTAINER}:{DATA_DIR}/{path}", str(heap)], check=True)

    data = heap.read_bytes()
    if len(data) != size:
        raise SystemExit(f"copied {len(data)} bytes but the table has {size} bytes")

    info = {
        "name": args.name,
        "time": datetime.now().isoformat(timespec="seconds"),
        "source": path,
        "relfilenode": relfilenode,
        "bytes": len(data),
        "pages": len(data) // 8192,
        "sha256": hashlib.sha256(data).hexdigest(),
    }
    (out_dir / f"{args.name}.json").write_text(json.dumps(info, indent=2) + "\n")

    print("snapshot:", heap.relative_to(ROOT))
    print("pages:", info["pages"])
    print("source:", path)


if __name__ == "__main__":
    main()
