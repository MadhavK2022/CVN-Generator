"""CVN (CRC-32) generator and comparer for Intel HEX ECU images.

  python cvn.py                      (opens a file picker)
  python cvn.py image.hex [more.hex ...] [--csv cvn_log.csv]
  python cvn.py --compare a.hex b.hex

Each run also saves the report next to the hex file as <hex name>-<CVN>.txt.

CVN = CRC-32/ISO-HDLC (zlib) run continuously over every contiguous data block
in address order; gaps are skipped. With --config, the named regions in that
JSON file are used instead, and holes inside a region count as its fill value:
  {"regions": [{"name": "app", "start": "0x0", "end": "0xFFFF"}], "fill": "0xFF"}
"""
import argparse, contextlib, csv, hashlib, io, json, re, sys, zlib
from datetime import datetime
from pathlib import Path

APP, VERSION = "CVN Generator", "1.3.0"      # keep in step with version_info.txt
AUTHOR = "Madhav Kalliyath"


def load_hex(path):
    mem, base, ended = {}, 0, False
    for no, line in enumerate(Path(path).read_text("ascii").splitlines(), 1):
        line = line.strip()
        if not line:
            continue
        where = f"{path}, line {no}"
        if ended:
            raise ValueError(f"{where}: data after end-of-file record")
        if line[0] != ":":
            raise ValueError(f"{where}: not an Intel HEX record")
        rec = bytes.fromhex(line[1:])
        if len(rec) < 5 or len(rec) != rec[0] + 5 or sum(rec) & 0xFF:
            raise ValueError(f"{where}: bad length or checksum")
        addr, kind, data = rec[1] << 8 | rec[2], rec[3], rec[4:-1]
        if kind == 0:
            for i, b in enumerate(data, base + addr):
                if i in mem:
                    raise ValueError(f"{where}: address {i:08X} written twice")
                mem[i] = b
        elif kind == 1:
            ended = True
        elif kind == 2:
            base = int.from_bytes(data, "big") << 4
        elif kind == 4:
            base = int.from_bytes(data, "big") << 16
        elif kind not in (3, 5):
            raise ValueError(f"{where}: unknown record type {kind}")
    if not ended:
        raise ValueError(f"{path}: no end-of-file record, file is truncated")
    return mem


def load_regions(path):
    cfg = json.loads(Path(path).read_text("utf-8"))
    regs = [(r["name"], int(r["start"], 0), int(r["end"], 0)) for r in cfg["regions"]]
    return regs, int(cfg["fill"], 0)


def calculate(mem, regions, fill):
    """Return (cvn, [(name, start, length, crc)])."""
    cvn, rows, used = 0, [], 0
    for name, lo, hi in regions:
        keys = [a for a in mem if lo <= a <= hi]
        if not keys:
            raise ValueError(f"region '{name}' has no data")
        a, b = min(keys), max(keys)
        data = bytes(mem.get(i, fill) for i in range(a, b + 1))
        used += len(keys)
        cvn = zlib.crc32(data, cvn)
        rows.append((name, a, len(data), zlib.crc32(data)))
    if used != len(mem):
        raise ValueError(f"regions cover {used} of {len(mem)} bytes; fix regions.json (missing or overlapping range)")
    return cvn, rows


def calculate_blocks(mem):
    """Same result shape as calculate(), one section per contiguous block."""
    if not mem:
        raise ValueError("hex file contains no data")
    cvn, rows, start, prev = 0, [], None, None
    for a in sorted(mem) + [None]:
        if start is not None and a != prev + 1:
            data = bytes(mem[i] for i in range(start, prev + 1))
            cvn = zlib.crc32(data, cvn)
            rows.append((f"block {len(rows) + 1}", start, len(data), zlib.crc32(data)))
            start = None
        if start is None:
            start = a
        prev = a if a is not None else -2
    return cvn, rows


def build_info(mem, rows):
    """Read ECU name, part, version and build time from text stored in the image."""
    info = dict.fromkeys(("name", "type", "part", "version", "built"), "not found in hex")
    stamp = rb"(\d+\.\d+\.\d+)\x00+([A-Z][a-z]{2}, \d\d [A-Z][a-z]{2} \d{4}, \d\d:\d\d:\d\d)"

    def aligned(pattern, data):
        # Strings start on 4-byte boundaries; without this check the last byte of
        # a preceding pointer can be read as an extra character.
        for m in re.finditer(rb"(?=" + pattern + rb")", data):
            if m.start() % 4 == 0:
                return m

    for _, start, size, _ in rows:
        data = bytes(mem.get(i, 0) for i in range(start & ~3, start + size))
        m = aligned(stamp, data)
        if m:
            info["version"], info["built"] = (g.decode() for g in m.groups())
        m = aligned(rb"([A-Za-z]\w{5,})\x00+(VCU)\x00+([\w-]{4,})\x00", data)
        if m:
            info["name"], info["type"], info["part"] = (g.decode() for g in m.groups())
    return info


def report(path, layout, cvn, rows, info, sha, now):
    f = Path(path)
    check = zlib.crc32(b"123456789")
    if check != 0xCBF43926:
        raise ValueError("CRC-32 self-test failed")
    line, bar = "-" * 78, "=" * 78
    item = lambda k, v: print(f"  {k:<16}: {v}")
    print(bar, "  CVN GENERATION REPORT", bar, sep="\n")
    item("File name", f.name)
    item("File size", f"{f.stat().st_size:,} bytes")
    item("SHA-256", sha)
    print(line)
    item("ECU name", info["name"])
    item("ECU type", info["type"])
    item("Part / ID", info["part"])
    item("Software version", info["version"])
    item("Build date/time", info["built"])
    print(line)
    item("CRC type", "CRC-32 (poly 04C11DB7, init FFFFFFFF, reflected, final XOR FFFFFFFF)")
    item("CRC self-test", f"PASS ({check:08X})")
    item("Hex checksums", "PASS (all records)")
    print(line)
    item("Address layout", layout)
    print(f"  {'Section':<14}{'Start':<11}{'End':<11}{'Size (bytes)':>13}   CRC-32")
    for name, start, n, crc in rows[:30]:
        print(f"  {name:<14}{start:08X}   {start + n - 1:08X}   {n:>13,}   {crc:08X}")
    if len(rows) > 30:
        print(f"  ... {len(rows) - 30} more blocks, all included in the CVN")
    print(f"  {'total':<36}{sum(r[2] for r in rows):>13,}")
    print(line)
    item("CVN", f"{cvn:08X}")
    item("CVN generated", now.strftime("%a, %d %b %Y, %H:%M:%S"))
    print(bar)


def compare(a, b, regions, join=16):
    for name, lo, hi in regions:
        keys = sorted(k for k in a.keys() | b.keys() if lo <= k <= hi)
        diff = [k for k in keys if a.get(k) != b.get(k)]
        print(f"{name}: {len(diff)} of {len(keys)} bytes differ")
        runs = []
        for k in diff:
            if runs and k - runs[-1][1] <= join:
                runs[-1][1] = k
            else:
                runs.append([k, k])
        for s, e in runs[:40]:
            print(f"  {s:08X}-{e:08X}")
        if len(runs) > 40:
            print(f"  ... {len(runs) - 40} more ranges")


def main(argv):
    p = argparse.ArgumentParser(description="CRC-32 CVN for Intel HEX images")
    p.add_argument("hex", nargs="+")
    p.add_argument("--version", action="version",
                   version=f"{APP} {VERSION} | Author: {AUTHOR}")
    p.add_argument("--config", help="optional JSON file naming the address regions")
    p.add_argument("--csv", help="append results to this log")
    p.add_argument("--compare", action="store_true", help="also compare two files")
    o = p.parse_args(argv)
    if o.compare and len(o.hex) != 2:
        p.error("--compare needs exactly two files")
    regions, fill = load_regions(o.config) if o.config else ([("image", 0, 0xFFFFFFFF)], None)
    mems, out = [], []
    for f in o.hex:
        mem = load_hex(f)
        mems.append(mem)
        if o.config:
            cvn, rows = calculate(mem, regions, fill)
            layout = "regions file"
        else:
            cvn, rows = calculate_blocks(mem)
            layout = "automatic (every data block, gaps skipped)"
        now = datetime.now()
        sha = hashlib.sha256(Path(f).read_bytes()).hexdigest()
        text = io.StringIO()
        with contextlib.redirect_stdout(text):
            report(f, layout, cvn, rows, build_info(mem, rows), sha, now)
        print(text.getvalue(), end="")
        txt = Path(f).with_name(f"{Path(f).stem}-{cvn:08X}.txt")
        txt.write_text(text.getvalue(), encoding="utf-8")
        print(f"Report saved: {txt}")
        out.append([now.isoformat(timespec="seconds"), Path(f).name, f"{cvn:08X}",
                    " ".join(f"{r[0]}={r[3]:08X}" for r in rows),
                    sha])
    if o.compare:
        compare(*mems, regions)
    if o.csv:
        new = not Path(o.csv).exists()
        with open(o.csv, "a", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            if new:
                w.writerow(["time", "file", "cvn", "region_crcs", "sha256"])
            w.writerows(out)


def own_window():
    """True when the exe was double-clicked or a file was dropped on it."""
    if not getattr(sys, "frozen", False) or not sys.stdin or not sys.stdin.isatty():
        return False
    import ctypes
    # The one-file exe is two processes; a shell sharing the console makes three.
    return ctypes.windll.kernel32.GetConsoleProcessList((ctypes.c_uint * 8)(), 8) <= 2


def pick_files():
    import tkinter
    from tkinter import filedialog
    root = tkinter.Tk()
    root.withdraw()
    if getattr(sys, "frozen", False):
        root.iconbitmap(default=sys.executable)
    root.attributes("-topmost", True)
    try:
        return list(filedialog.askopenfilenames(
            parent=root, title="Add ECU hex file(s)",
            filetypes=[("Intel HEX files", "*.hex"), ("All files", "*.*")]))
    finally:
        root.destroy()


def run(argv):
    try:
        main(argv)
        return 0
    except (ValueError, OSError, KeyError) as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 1


def run_picker():
    print(f"{APP} {VERSION}\nSelect the hex file(s) in the window that opens.\n")
    files = pick_files()
    if not files:
        print("No file selected.")
    # One at a time, so a bad file does not stop the others.
    return max([run(["--", f]) for f in files], default=0)


if __name__ == "__main__":
    code = run(sys.argv[1:]) if len(sys.argv) > 1 else run_picker()
    if own_window():
        while input("\nType A to add another hex file, or press Enter to close: ").strip().lower() == "a":
            code = run_picker()
    sys.exit(code)
