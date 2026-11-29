from pathlib import Path

from database.db import connect

ROOT = Path(__file__).resolve().parent.parent

SETTINGS = [
    "server_version",
    "block_size",
    "segment_size",
    "data_checksums",
    "server_encoding",
    "autovacuum",
    "shared_buffers",
    "full_page_writes",
    "wal_level",
]


def main():
    lines = []
    with connect() as conn:
        lines.append(conn.execute("SELECT version()").fetchone()[0])
        for name in SETTINGS:
            value = conn.execute(f"SHOW {name}").fetchone()[0]
            lines.append(f"{name} = {value}")
        ext = conn.execute("SELECT extversion FROM pg_extension WHERE extname = 'pageinspect'").fetchone()
        lines.append(f"pageinspect = {ext[0] if ext else 'not installed'}")
        table = conn.execute("SELECT reloptions, pg_relation_filepath(oid) FROM pg_class WHERE relname = 'secrets'").fetchone()
        if table:
            lines.append(f"secrets options = {table[0]}")
            lines.append(f"secrets file = {table[1]}")

    text = "\n".join(lines) + "\n"
    out = ROOT / "docs" / "environment.txt"
    out.parent.mkdir(exist_ok=True)
    out.write_text(text)
    print(text)


if __name__ == "__main__":
    main()
