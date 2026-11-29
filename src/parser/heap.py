import struct

PAGE_SIZE = 8192
HEADER_SIZE = 24
TUPLE_HEADER_SIZE = 23

LP_UNUSED = 0
LP_NORMAL = 1
LP_REDIRECT = 2
LP_DEAD = 3
LP_NAMES = {LP_UNUSED: "unused", LP_NORMAL: "normal", LP_REDIRECT: "redirect", LP_DEAD: "dead"}

HEAP_XMAX_INVALID = 0x0800


def parse_page_header(page):
    xlogid, xrecoff, checksum, flags, lower, upper, special, size_version, prune_xid = struct.unpack_from(
        "<IIHHHHHHI", page, 0
    )
    return {
        "lsn": f"{xlogid:X}/{xrecoff:X}",
        "checksum": checksum,
        "flags": flags,
        "lower": lower,
        "upper": upper,
        "special": special,
        "page_size": size_version & 0xFF00,
        "version": size_version & 0x00FF,
        "prune_xid": prune_xid,
        "line_pointers": max(0, (lower - HEADER_SIZE) // 4),
    }


def parse_line_pointers(page, count):
    pointers = []
    for i in range(count):
        value = struct.unpack_from("<I", page, HEADER_SIZE + 4 * i)[0]
        pointers.append({
            "lp": i + 1,
            "off": value & 0x7FFF,
            "flags": (value >> 15) & 0x3,
            "len": value >> 17,
        })
    return pointers


def parse_tuple_header(page, off):
    xmin, xmax, cid, bi_hi, bi_lo, posid, infomask2, infomask, hoff = struct.unpack_from("<IIIHHHHHB", page, off)
    return {
        "xmin": xmin,
        "xmax": xmax,
        "ctid": ((bi_hi << 16) | bi_lo, posid),
        "natts": infomask2 & 0x07FF,
        "infomask": infomask,
        "hoff": hoff,
    }


def read_text(page, pos):
    if page[pos] == 0:
        pos = (pos + 3) & ~3
    first = page[pos]
    if first == 0x01:
        raise ValueError("TOAST pointer, not supported")
    if first & 0x01:
        length = first >> 1
        return page[pos + 1:pos + length].decode("utf-8"), pos + length
    header = struct.unpack_from("<I", page, pos)[0]
    if header & 0x03:
        raise ValueError("compressed value, not supported")
    length = header >> 2
    return page[pos + 4:pos + length].decode("utf-8"), pos + length


def decode_secrets_row(page, off, length, hoff):
    pos = off + hoff
    row_id = struct.unpack_from("<i", page, pos)[0]
    secret, end = read_text(page, pos + 4)
    if end > off + length:
        raise ValueError("value runs past the end of the tuple")
    return row_id, secret


def parse_page(page, page_no):
    header = parse_page_header(page)
    records = []
    if header["upper"] == 0:
        return header, records
    if not (HEADER_SIZE <= header["lower"] <= header["upper"] <= header["special"] <= PAGE_SIZE):
        header["error"] = "bad page header"
        return header, records

    for lp in parse_line_pointers(page, header["line_pointers"]):
        rec = {
            "page": page_no,
            "lp": lp["lp"],
            "lp_flags": LP_NAMES[lp["flags"]],
            "lp_off": lp["off"],
            "lp_len": lp["len"],
            "xmin": None,
            "xmax": None,
            "status": None,
            "id": None,
            "secret": None,
            "error": None,
        }
        records.append(rec)

        if lp["flags"] != LP_NORMAL:
            rec["status"] = "no data" if lp["len"] == 0 else LP_NAMES[lp["flags"]]
            continue
        if lp["off"] + lp["len"] > PAGE_SIZE or lp["len"] < TUPLE_HEADER_SIZE:
            rec["error"] = "line pointer out of range"
            continue

        tup = parse_tuple_header(page, lp["off"])
        rec["xmin"] = tup["xmin"]
        rec["xmax"] = tup["xmax"]
        deleted = tup["xmax"] != 0 and not (tup["infomask"] & HEAP_XMAX_INVALID)
        rec["status"] = "deleted" if deleted else "live"
        try:
            rec["id"], rec["secret"] = decode_secrets_row(page, lp["off"], lp["len"], tup["hoff"])
        except (ValueError, struct.error, UnicodeDecodeError) as e:
            rec["error"] = str(e)
    return header, records


def parse_file(path):
    with open(path, "rb") as f:
        data = f.read()
    if len(data) % PAGE_SIZE != 0:
        raise ValueError(f"{path}: size {len(data)} is not a multiple of {PAGE_SIZE}")
    pages = []
    records = []
    for page_no in range(len(data) // PAGE_SIZE):
        page = data[page_no * PAGE_SIZE:(page_no + 1) * PAGE_SIZE]
        header, recs = parse_page(page, page_no)
        header["page"] = page_no
        pages.append(header)
        records.extend(recs)
    return pages, records
