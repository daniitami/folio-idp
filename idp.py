"""Local development database and image OCR entry point."""
import argparse
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import tempfile

import psycopg
from psycopg import sql
from protection import scan, seal, unseal, write_private

ROOT = Path(os.environ["LOCALAPPDATA"]) / "IDP-prototype"
DATA = ROOT / "pg17"
PRIVATE_PG = Path(__file__).resolve().parent / ".local" / "pg-17.12" / "pgsql" / "bin"
PG = Path(os.getenv("PG_BIN", PRIVATE_PG if (PRIVATE_PG / "pg_ctl.exe").is_file()
                    else r"C:\Program Files\PostgreSQL\17\bin"))
OCR = os.getenv("TESSERACT_CMD") or shutil.which("tesseract") or r"C:\Program Files\Tesseract-OCR\tesseract.exe"
PORT = 55432


def control(*args, check=True):
    return subprocess.run([PG / "pg_ctl.exe", "-D", DATA, *args], check=check)


def password_for(role):
    path = ROOT / (role + ".dpapi")
    if path.exists():
        return unseal(path.read_bytes(), role).decode()
    return (ROOT / role).read_text().strip()


def protect_credentials():
    for role in ("idp_admin", "idp_app"):
        old = ROOT / role
        if old.exists():
            raw = old.read_text().strip().encode()
            path = ROOT / (role + ".dpapi")
            if not path.exists():
                write_private(path, raw, role)
            if unseal(path.read_bytes(), role) != raw:
                raise RuntimeError("Credential mismatch. Original retained.")
            old.unlink()


def connect(admin=False):
    role = "idp_admin" if admin else "idp_app"
    return psycopg.connect(host="127.0.0.1", port=PORT, user=role,
                           password=password_for(role),
                           dbname="postgres" if admin else "idp",
                           connect_timeout=5, autocommit=admin)


def start():
    ROOT.mkdir(parents=True, exist_ok=True)
    if not (DATA / "PG_VERSION").exists():
        for role in ("idp_admin", "idp_app"):
            path = ROOT / (role + ".dpapi")
            if not path.exists() and not (ROOT / role).exists():
                write_private(path, secrets.token_urlsafe(32).encode(), role)
        with tempfile.NamedTemporaryFile(dir=ROOT, delete_on_close=False) as pw:
            pw.write(password_for("idp_admin").encode() + b"\n")
            pw.close()
            subprocess.run([PG / "initdb.exe", "-D", DATA, "-U", "idp_admin",
                            "--pwfile", pw.name, "--auth=scram-sha-256",
                            "--encoding=UTF8", "--locale=C"], check=True)
        with (DATA / "postgresql.conf").open("a") as f:
            f.write(f"\nlisten_addresses = '127.0.0.1'\nport = {PORT}\n")
    if control("status", check=False).returncode == 3:
        control("start", "-l", ROOT / "postgres.log", "-w")
    with connect(admin=True) as db:
        if not db.execute("SELECT 1 FROM pg_roles WHERE rolname='idp_app'").fetchone():
            password = password_for("idp_app")
            db.execute(sql.SQL("CREATE ROLE idp_app LOGIN PASSWORD {}").format(sql.Literal(password)))
        if not db.execute("SELECT 1 FROM pg_database WHERE datname='idp'").fetchone():
            db.execute("CREATE DATABASE idp OWNER idp_app")
    with connect() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS ocr_results (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            filename text NOT NULL,
            language text NOT NULL,
            extracted_text text NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now()
        )""")
        db.execute("ALTER TABLE ocr_results ADD COLUMN IF NOT EXISTS protected_text bytea")
        for key, text in db.execute("SELECT id,extracted_text FROM ocr_results WHERE protected_text IS NULL FOR UPDATE").fetchall():
            protected = seal(text.encode(), "cli-ocr")
            if unseal(protected, "cli-ocr").decode() != text:
                raise ValueError("OCR record verification failed")
            db.execute("UPDATE ocr_results SET protected_text=%s,extracted_text='' WHERE id=%s",
                       (protected, key))
    protect_credentials()
    print(f"PostgreSQL ready on 127.0.0.1:{PORT}/idp")


def ingest(path, language="eng"):
    from worker import run
    if language not in ("eng","spa","spa+eng") or path.stat().st_size > 20*1024*1024:
        raise ValueError("Unknown language or oversized file")
    data = path.read_bytes()
    scan(data, path.name)
    content = "\n".join(text for _,text,_ in run(data,"ocr",0,False,language)).strip()
    if not content:
        raise ValueError("No text recognized")
    with connect() as db:
        return db.execute("""INSERT INTO ocr_results (filename, language, extracted_text, protected_text)
                             VALUES (%s, %s, '', %s) RETURNING id""",
                          (path.name, language, seal(content.encode(), "cli-ocr"))).fetchone()[0]


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("start")
    commands.add_parser("stop")
    ocr = commands.add_parser("ocr")
    ocr.add_argument("image", type=Path)
    ocr.add_argument("--lang", default="eng")
    args = parser.parse_args()
    if args.command == "start":
        start()
    elif args.command == "stop":
        control("stop", "-w")
    else:
        print("Saved OCR result", ingest(args.image, args.lang))
