"""Local development database and image OCR entry point."""
import argparse
import os
from pathlib import Path
import secrets
import shutil
import subprocess

import psycopg
from psycopg import sql

ROOT = Path(os.environ["LOCALAPPDATA"]) / "IDP-prototype"
DATA = ROOT / "pg17"
PG = Path(os.getenv("PG_BIN", r"C:\Program Files\PostgreSQL\17\bin"))
OCR = os.getenv("TESSERACT_CMD") or shutil.which("tesseract") or r"C:\Program Files\Tesseract-OCR\tesseract.exe"
PORT = 55432


def control(*args, check=True):
    return subprocess.run([PG / "pg_ctl.exe", "-D", DATA, *args], check=check)


def connect(admin=False):
    role = "idp_admin" if admin else "idp_app"
    return psycopg.connect(host="127.0.0.1", port=PORT, user=role,
                           password=(ROOT / role).read_text().strip(),
                           dbname="postgres" if admin else "idp",
                           connect_timeout=5, autocommit=admin)


def start():
    ROOT.mkdir(parents=True, exist_ok=True)
    if not (DATA / "PG_VERSION").exists():
        for role in ("idp_admin", "idp_app"):
            if not (ROOT / role).exists():
                with (ROOT / role).open("x") as f:
                    f.write(secrets.token_urlsafe(32) + "\n")
        subprocess.run([PG / "initdb.exe", "-D", DATA, "-U", "idp_admin",
                        "--pwfile", ROOT / "idp_admin", "--auth=scram-sha-256",
                        "--encoding=UTF8", "--locale=C"], check=True)
        with (DATA / "postgresql.conf").open("a") as f:
            f.write(f"\nlisten_addresses = '127.0.0.1'\nport = {PORT}\n")
    if control("status", check=False).returncode == 3:
        control("start", "-l", ROOT / "postgres.log", "-w")
    with connect(admin=True) as db:
        if not db.execute("SELECT 1 FROM pg_roles WHERE rolname='idp_app'").fetchone():
            password = (ROOT / "idp_app").read_text().strip()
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
    print(f"PostgreSQL ready on 127.0.0.1:{PORT}/idp")


def ingest(path, language="eng"):
    result = subprocess.run([OCR, path.resolve(strict=True), "stdout", "-l", language],
                            check=True, stdout=subprocess.PIPE, timeout=120)
    content = result.stdout.decode("utf-8").strip()
    if not content:
        raise ValueError("No text recognized")
    with connect() as db:
        return db.execute("""INSERT INTO ocr_results (filename, language, extracted_text)
                             VALUES (%s, %s, %s) RETURNING id""",
                          (path.name, language, content)).fetchone()[0]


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
