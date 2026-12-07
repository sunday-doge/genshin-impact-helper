"""Read-only Chromium LevelDB (Local Storage) extractor.

The SST footer/blocks in Chromium's LevelDB build do not line up with the
naive footer parser, so this scans blocks by chaining CRC32C trailers:
every block is  <content> <type:1> <crc32c:4>  where crc32c covers <content>.
Block type 0 = raw, 1 = Snappy.

Usage:
    python read_chromium_localstorage.py <leveldb-dir> [origin] [out.json]
"""
import glob
import json
import os
import struct
import sys

TABLE = []


def _table():
    poly = 0x82F63B78
    for i in range(256):
        c = i
        for _ in range(8):
            c = (c >> 1) ^ poly if c & 1 else c >> 1
        TABLE.append(c)


_table()


def crc32c(data: bytes) -> int:
    crc = 0xFFFFFFFF
    for b in data:
        crc = (crc >> 8) ^ TABLE[(crc ^ b) & 0xFF]
    return crc ^ 0xFFFFFFFF


def mask_crc(crc: int) -> int:
    """LevelDB stores masked CRC32C: rotate right 15, then add kMaskDelta."""
    rotated = ((crc >> 15) | (crc << 17)) & 0xFFFFFFFF
    return (rotated + 0xA282EAD8) & 0xFFFFFFFF


def read_varint(buf: bytes, pos: int):
    result = 0
    shift = 0
    while True:
        b = buf[pos]
        pos += 1
        result |= (b & 0x7F) << shift
        if not b & 0x80:
            return result, pos
        shift += 7


def snappy_decompress(data: bytes) -> bytes:
    ulen, pos = read_varint(data, 0)
    out = bytearray()
    n = len(data)
    while pos < n:
        tag = data[pos]
        pos += 1
        typ = tag & 0x03
        if typ == 0:
            ln = tag >> 2
            if ln < 60:
                ln += 1
            else:
                extra = ln - 59
                ln = int.from_bytes(data[pos : pos + extra], "little") + 1
                pos += extra
            out += data[pos : pos + ln]
            pos += ln
        else:
            if typ == 1:
                ln = ((tag >> 2) & 0x07) + 4
                off = ((tag >> 5) << 8) | data[pos]
                pos += 1
            elif typ == 2:
                ln = (tag >> 2) + 1
                off = int.from_bytes(data[pos : pos + 2], "little")
                pos += 2
            else:
                ln = (tag >> 2) + 1
                off = int.from_bytes(data[pos : pos + 4], "little")
                pos += 4
            if off == 0 or off > len(out):
                raise ValueError(f"snappy: bad offset {off}")
            start = len(out) - off
            for i in range(ln):
                out.append(out[start + i])
    if len(out) != ulen:
        raise ValueError(f"snappy: size {len(out)} != {ulen}")
    return bytes(out)


def iter_blocks(data: bytes, limit: int = 0):
    pos = 0
    n = len(data)
    while pos + 10 < n:
        crc = 0xFFFFFFFF
        found = -1
        for e in range(pos, n - 5):
            if data[e] in (0, 1) and mask_crc(crc ^ 0xFFFFFFFF) == int.from_bytes(data[e + 1 : e + 5], "little"):
                found = e
                break
            crc = (crc >> 8) ^ TABLE[(crc ^ data[e]) & 0xFF]
        if found < 0:
            return
        content = data[pos:found]
        typ = data[found]
        if typ == 1:
            try:
                content = snappy_decompress(content)
            except ValueError:
                content = b""
        yield content
        pos = found + 5
        limit -= 1
        if limit and limit <= 0:
            return


def parse_block_entries(block: bytes):
    if len(block) < 8:
        return []
    nrest = struct.unpack_from("<I", block, len(block) - 4)[0]
    restarts_start = len(block) - 4 - nrest * 4
    if restarts_start < 0:
        return []
    entries = []
    pos = 0
    key = b""
    try:
        while pos < restarts_start:
            shared, pos = read_varint(block, pos)
            non_shared, pos = read_varint(block, pos)
            vlen, pos = read_varint(block, pos)
            key = key[:shared] + block[pos : pos + non_shared]
            pos += non_shared
            val = block[pos : pos + vlen]
            pos += vlen
            entries.append((key, val))
    except (IndexError, ValueError):
        pass
    return entries


def iter_wal(path: str):
    with open(path, "rb") as fh:
        data = fh.read()
    pos = 0
    buf = b""
    batches = []
    while pos + 7 <= len(data):
        size = struct.unpack_from("<H", data, pos + 4)[0]
        typ = data[pos + 6]
        chunk = data[pos + 7 : pos + 7 + size]
        pos += 7 + size
        if typ == 1:
            batches.append(chunk)
        elif typ == 2:
            buf = chunk
        elif typ == 3:
            buf += chunk
        elif typ == 4:
            batches.append(buf + chunk)
            buf = b""
    for batch in batches:
        if len(batch) < 12:
            continue
        count = struct.unpack_from("<I", batch, 8)[0]
        p = 12
        for _ in range(count):
            try:
                tag = batch[p]
                p += 1
                klen, p = read_varint(batch, p)
                key = batch[p : p + klen]
                p += klen
                if tag == 1:
                    vlen, p = read_varint(batch, p)
                    val = batch[p : p + vlen]
                    p += vlen
                    yield key, val
            except (IndexError, ValueError):
                break


def decode_value(raw: bytes) -> str:
    if not raw:
        return ""
    enc = raw[0]
    body = raw[1:]
    if enc == 0:
        return body.decode("utf-16-le", errors="replace")
    return body.decode("latin-1", errors="replace")


def main() -> None:
    directory = sys.argv[1]
    origin = sys.argv[2] if len(sys.argv) > 2 else "cocogoat.work"
    out_path = sys.argv[3] if len(sys.argv) > 3 else os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "..", "data", "cocogoat-localstorage.json"
    )
    prefix = f"_{origin}".encode()

    found = {}
    for path in sorted(glob.glob(os.path.join(directory, "*"))):
        name = os.path.basename(path)
        try:
            if name.endswith(".ldb"):
                with open(path, "rb") as fh:
                    data = fh.read()
                pairs = []
                for block in iter_blocks(data):
                    pairs.extend(parse_block_entries(block))
            elif name.endswith(".log"):
                pairs = list(iter_wal(path))
            else:
                continue
            for key, val in pairs:
                if not key.startswith(prefix):
                    continue
                raw_key = key[len(prefix) :]
                if raw_key.startswith(b"\x00\x01"):
                    raw_key = raw_key[2:]
                text_key = raw_key.decode("utf-8", errors="replace")
                found.setdefault(text_key, decode_value(val))
        except Exception as exc:  # pragma: no cover
            print(f"[warn] {name}: {type(exc).__name__} {exc}", file=sys.stderr)

    print(f"keys for {origin}: {len(found)}")
    for k, v in found.items():
        snippet = v[:100].replace("\n", " ")
        print(f"  {k!r:50} len={len(v):>8}  {snippet!r}")

    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as fh:
        json.dump(found, fh, ensure_ascii=False, indent=1)
    print(f"written: {os.path.abspath(out_path)}")


if __name__ == "__main__":
    main()
