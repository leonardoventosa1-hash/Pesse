#!/usr/bin/env python3
"""Manual connection check. No real backup, object download, DB dump or deletion."""
import datetime as dt
import importlib.util
import json
import os
from pathlib import Path
import re
import sys
import subprocess
import tempfile
import urllib.parse as url

spec = importlib.util.spec_from_file_location("cloud", Path(__file__).with_name("backup-cloud.py"))
cloud = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cloud)
storage = cloud.storage

def preflight(env):
    required = ("PESSE_DB_URL", "PESSE_SUPABASE_URL", "PESSE_SUPABASE_SECRET_KEY",
                "PESSE_AGE_RECIPIENT", "PESSE_DRIVE_CLIENT_ID", "PESSE_DRIVE_CLIENT_SECRET",
                "PESSE_DRIVE_REFRESH_TOKEN", "PESSE_DRIVE_FOLDER_ID")
    if any(not env.get(key) for key in required):
        raise ValueError("Incomplete configuration")
    if env.get("PESSE_BACKUP_ENABLE") != "false":
        raise ValueError("The real backup must remain disabled")
    if env["PESSE_SUPABASE_URL"] != storage.ENDPOINT or not re.fullmatch(r"sb_secret_[A-Za-z0-9_-]+", env["PESSE_SUPABASE_SECRET_KEY"]):
        raise ValueError("Unexpected project or secret type")
    if not re.fullmatch(r"age1[0-9a-z]+", env["PESSE_AGE_RECIPIENT"]):
        raise ValueError("Expected public age recipient")
    folder = cloud.validate_folder_id(env["PESSE_DRIVE_FOLDER_ID"])
    body = url.urlencode({"client_id":env["PESSE_DRIVE_CLIENT_ID"],
        "client_secret":env["PESSE_DRIVE_CLIENT_SECRET"], "refresh_token":env["PESSE_DRIVE_REFRESH_TOKEN"],
        "grant_type":"refresh_token"}).encode()
    renewal = cloud.decode(cloud.request("https://oauth2.googleapis.com/token", "POST", body,
        {"Content-Type":"application/x-www-form-urlencoded"}))
    if not renewal.get("access_token") or renewal.get("token_type", "").lower() != "bearer":
        raise ValueError("Invalid OAuth renewal")
    if "scope" in renewal and set(renewal["scope"].split()) != {"https://www.googleapis.com/auth/drive.file"}:
        raise ValueError("Unexpected OAuth scope")
    token = renewal["access_token"]
    cloud.verify_folder(token, folder)
    print("Drive token and private writable destination: OK")
    # Read metadata only, with the same size and count limits as the real exporter.
    try:
        plan = storage.inventory(env["PESSE_DB_URL"])
    except storage.ConnectionConfigError as exc:
        print("PostgreSQL connection configuration rejected: "+exc.reason, flush=True)
        raise
    except subprocess.CalledProcessError:
        print("PostgreSQL read-only query failed (authentication, network or query).", flush=True)
        raise
    except ValueError as exc:
        reasons = {"Unexpected inventory count", "Invalid bucket", "Invalid object metadata", "Storage budget exceeded before download"}
        print("Inventory validation rejected: "+(str(exc) if str(exc) in reasons else "unclassified metadata"), flush=True)
        raise
    print("PostgreSQL read-only inventory and limits: OK")
    # Read bucket metadata only; never fetch any object bytes.
    buckets = cloud.decode(cloud.request(storage.ENDPOINT + "/storage/v1/bucket",
        headers={"apikey":env["PESSE_SUPABASE_SECRET_KEY"]}))
    if not isinstance(buckets,list) or {b.get("id") for b in buckets} != {b["name"] for b in plan["buckets"]}:
        raise RuntimeError("Storage bucket metadata differs from database")
    print("Supabase Storage API and bucket inventory: OK")
    os.umask(0o077)
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%d-%H%M%S")
    with tempfile.TemporaryDirectory(prefix="pesse-preflight-") as tmp:
        root=Path(tmp)
        plain=root/"probe.txt"
        plain.write_text("Pesse synthetic connectivity test. No production information.\n",encoding="utf-8")
        encrypted=root/("pesse-preflight-"+stamp+".txt.age")
        cloud.run(["age","-r",env["PESSE_AGE_RECIPIENT"],"-o",str(encrypted),str(plain)])
        _, sha=cloud.upload(encrypted,token,folder,purpose="preflight")
        record={"status":"verified-synthetic-upload","bytes":encrypted.stat().st_size,"sha256":sha,"created_utc":stamp}
        print(json.dumps(record))
        if env.get("GITHUB_STEP_SUMMARY"):
            with open(env["GITHUB_STEP_SUMMARY"],"a",encoding="utf-8") as out:
                out.write("### Pesse connectivity preflight passed\n\n"+json.dumps(record)+"\n")
    print("Synthetic encrypted file uploaded and verified; no production backup created.")

if __name__=="__main__":
    try:
        preflight(os.environ.copy())
    except Exception as exc:
        print("Preflight failed safely ("+type(exc).__name__+"). No production data copied.",file=sys.stderr)
        sys.exit(1)
