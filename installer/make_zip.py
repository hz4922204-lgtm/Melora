#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Create a portable Melora zip with forward-slash entries.

The Windows Explorer "compress" dialog and Compress-Archive differ in whether
they emit directory entries or backslashes.  A plain deterministic zip keeps
the release assets identical in structure to the previous releases.
"""
import argparse
import os
import sys
import zipfile


def build_zip(source, output, prefix="Melora", compression=9):
    source = os.path.abspath(source)
    output = os.path.abspath(output)
    if not os.path.isdir(source):
        raise SystemExit("source directory not found: " + source)
    files = []
    for base, dirs, names in os.walk(source):
        dirs.sort()
        for name in sorted(names):
            full = os.path.join(base, name)
            rel = os.path.relpath(full, source).replace(os.sep, "/")
            arc = (prefix.rstrip("/") + "/" + rel) if prefix else rel
            files.append((arc, full))
    if not files:
        raise SystemExit("source directory is empty: " + source)
    files.sort(key=lambda item: item[0].lower())
    folder = os.path.dirname(output)
    if folder and not os.path.isdir(folder):
        os.makedirs(folder, exist_ok=True)
    tmp = output + ".tmp"
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED,
                         compresslevel=compression) as archive:
        for arc, full in files:
            archive.write(full, arc)
    os.replace(tmp, output)
    return len(files), os.path.getsize(output)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", help="directory whose contents are zipped")
    parser.add_argument("output", help="destination .zip path")
    parser.add_argument("--prefix", default="Melora",
                        help="top-level folder inside the zip (default Melora)")
    parser.add_argument("--compression", type=int, default=9)
    args = parser.parse_args(argv)
    count, size = build_zip(args.source, args.output, args.prefix,
                            args.compression)
    print("%d files -> %s (%d bytes)" % (count, os.path.abspath(args.output),
                                         size))
    return 0


if __name__ == "__main__":
    sys.exit(main())
