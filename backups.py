"""Encrypted, verifiable pg_dump archives for the current Windows profile."""
import argparse
from datetime import datetime, timezone
import os
from pathlib import Path
import secrets
import subprocess
import threading

from idp import PG, ROOT, PORT, password_for
from protection import seal, unseal

FOLDER = ROOT / "backups"
CHUNK = 1024 * 1024
LOCK = threading.Lock()


def pack(stream, output):
    nonce = secrets.token_bytes(16)
    output.write(b"FOLIO1"+nonce)
    index = 0
    while True:
        block = stream.read(CHUNK)
        data = seal(b"1"+block if block else b"0", f"backup/{nonce.hex()}/{index}")
        output.write(len(data).to_bytes(4, "big"))
        output.write(data)
        if not block:
            break
        index += 1


def unpack(stream, output):
    header = stream.read(22)
    if len(header) != 22 or not header.startswith(b"FOLIO1"):
        raise ValueError("Invalid backup header")
    index = 0
    while True:
        size = int.from_bytes(stream.read(4), "big")
        if not 0 < size <= 2 * CHUNK:
            raise ValueError("Invalid backup block")
        raw = unseal(stream.read(size), f"backup/{header[6:].hex()}/{index}")
        if raw == b"0" and not stream.read(1):
            return
        if not raw.startswith(b"1"):
            raise ValueError("Invalid backup end marker")
        output.write(raw[1:])
        index += 1


def verify(path):
    # Parse the full archive, without connecting to or modifying a database.
    with path.open("rb") as stream, subprocess.Popen(
            [PG / "pg_restore.exe", "--file=-"], stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL) as restore:
        unpack(stream, restore.stdin)
        restore.stdin.close()
        if restore.wait(timeout=120):
            raise RuntimeError("Invalid pg_dump archive")


def backup(kind="manual"):
    with LOCK:
        FOLDER.mkdir(exist_ok=True, parents=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        dest = FOLDER / f"{kind}-{stamp}.folio"
        temp = dest.with_suffix(".partial")
        env = dict(os.environ, PGPASSWORD=password_for("idp_app"), PGCONNECT_TIMEOUT="5")
        try:
            with temp.open("xb") as out, subprocess.Popen(
                    [PG / "pg_dump.exe", "-Fc", "-w", "-h", "127.0.0.1",
                     "-p", str(PORT), "-U", "idp_app", "-d", "idp"],
                    stdout=subprocess.PIPE, env=env) as dump:
                pack(dump.stdout, out)
                if dump.wait(timeout=120):
                    raise RuntimeError("Database backup failed")
            verify(temp)
            temp.rename(dest)
        finally:
            temp.unlink(missing_ok=True)
        return dest


def daily():
    today = datetime.now(timezone.utc).strftime("%Y%m%d")
    if not list(FOLDER.glob(f"daily-{today}T*.folio")):
        backup("daily")
        for old in sorted(FOLDER.glob("daily-????????T????????????Z.folio"))[:-7]:
            old.unlink()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--verify", type=Path)
    parser.add_argument("--export", type=Path, help="Backup to decrypt for offline recovery")
    parser.add_argument("--output", type=Path, help="New unencrypted pg_dump file")
    args = parser.parse_args()
    if args.export:
        if not args.output:
            parser.error("Supply --output for a private recovery location.")
        verify(args.export)
        with args.export.open("rb") as src, args.output.open("xb") as dst:
            unpack(src, dst)
    elif args.verify:
        verify(args.verify)
        print("Archive verified")
    else:
        print(backup())
