# CVN Generator

Generates a CVN (Calibration Verification Number) from an Intel HEX file using CRC-32, and saves a text report as a release record.

The same hex data always gives the same CVN. Changing a single bit changes it.

> **Note:** this CVN is calculated offline from the hex file. ECU manufacturers choose their own CVN algorithm and address ranges, so it will not necessarily match the value an ECU reports over OBD (Service 09, InfoType 06).

## Features

- Select files in a window, drag and drop them, or use the command line
- Works with any address layout, with no setup
- Checks every hex record and rejects corrupt or truncated files
- Saves a report next to the hex file, named `<hex name>-<CVN>.txt`
- Compares two hex files and lists the address ranges that differ
- Can add each result to a CSV log
- Needs no extra Python packages and makes no network connections

## Usage

### Windows exe

Double-click `CVN_Generator.exe` and select one or more hex files, or drag hex files onto it. Python is not required.

The exe is not digitally signed, so Windows may show "Unknown publisher".

### Python script

Developed on Python 3.11.

```
python cvn.py                                  # open the file picker
python cvn.py firmware.hex                     # one file
python cvn.py a.hex b.hex --csv cvn_log.csv    # several files, added to a log
python cvn.py --compare old.hex new.hex        # reports plus differences
```

The exe accepts the same options.

| Option | Purpose |
|---|---|
| `--csv FILE` | Append the time, file name, CVN, section CRCs and SHA-256 to a CSV log |
| `--compare` | Also compare the two files given |
| `--config FILE` | Use named address regions (see below) |
| `--version` | Show the version and author |

The exit code is `0` on success, `1` if a file is rejected and `2` for invalid options, so it can be used in a build pipeline.

## Example report

```
==============================================================================
  CVN GENERATION REPORT
==============================================================================
  File name       : stm32.hex
  File size       : 22,581 bytes
  SHA-256         : 0bae6025ca7e0348291f76b66d085301badff1e9298a3e054a05add0d256a818
------------------------------------------------------------------------------
  ECU name        : not found in hex
  ECU type        : not found in hex
  Part / ID       : not found in hex
  Software version: not found in hex
  Build date/time : not found in hex
------------------------------------------------------------------------------
  CRC type        : CRC-32 (poly 04C11DB7, init FFFFFFFF, reflected, final XOR FFFFFFFF)
  CRC self-test   : PASS (CBF43926)
  Hex checksums   : PASS (all records)
------------------------------------------------------------------------------
  Address layout  : automatic (every data block, gaps skipped)
  Section       Start      End         Size (bytes)   CRC-32
  block 1       08000000   08001387           5,000   C7DD16CA
  block 2       08010000   08010BB7           3,000   A0DA1D24
  total                                       8,000
------------------------------------------------------------------------------
  CVN             : 64E979F1
  CVN generated   : Wed, 23 Dec 2026, 15:57:27
==============================================================================
```

ECU name, version and build date are filled in only when the hex stores them as text in a layout the tool recognises.

## How the CVN is calculated

1. Read the hex file, check each record and place each data byte at its address.
2. Split the data into contiguous blocks and sort them by address.
3. Run one continuous CRC-32 over all blocks. Gaps between blocks are skipped.

Each block's own CRC-32 is also listed. The CVN is not a sum or XOR of those values.

| CRC-32 parameter | Value |
|---|---|
| Polynomial | `0x04C11DB7` (reflected: `0xEDB88320`) |
| Initial value | `0xFFFFFFFF` |
| Input / output reflected | Yes / yes |
| Final XOR | `0xFFFFFFFF` |
| Check value for `123456789` | `CBF43926` |

Rebuilding unchanged source code can still change the CVN if the build embeds a date or build ID. Archive the released hex file with its report.

## Named regions (optional)

To use section names such as "calibration" and "application", pass a JSON file with `--config`:

```json
{
  "regions": [
    {"name": "calibration", "start": "0x08000000", "end": "0x0800FFFF"},
    {"name": "application", "start": "0x08010000", "end": "0x080FFFFF"}
  ],
  "fill": "0xFF"
}
```

- Regions are processed in the order listed.
- Each region is hashed from its first to its last programmed byte. Gaps inside that span count as the `fill` value.
- Every byte in the hex must belong to exactly one region, otherwise the file is rejected.

The CVN can differ from the automatic one if a region contains gaps or the regions are not in address order.

## Building the exe

On Windows with Python installed:

```
build_exe.bat
```

This creates a virtual environment in `%TEMP%\cvn_build`, installs PyInstaller from PyPI and writes `CVN_Generator.exe` to this folder. The version number is set in both `cvn.py` and `version_info.txt`.

## Limitations

- Intel HEX only; `.s19`, `.bin` and `.elf` files are not supported.
- Large files take longer: a 4 MB image takes about 9 seconds.
- CRC-32 detects accidental changes. It is not a security signature; use the SHA-256 in the report to confirm a file is identical.

## Author

Madhav Kalliyath
