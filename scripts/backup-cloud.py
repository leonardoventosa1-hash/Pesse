#!/usr/bin/env python3
"""Opt-in cloud export. No deletion, no public artifacts; errors fail closed."""
import datetime as dt
import backup_storage_cloud as storage
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import urllib.parse as url
import urllib.request as http

ROOT = Path(__file__).resolve().parent.parent
DRIVE = "https://www.googleapis.com/drive/v3/files"
UPLOAD = "https://www.googleapis.com/upload/drive/v3/files"
FIELDS = "id,name,size,sha256Checksum,parents,shared,trashed"
MIME = "application/octet-stream"

class NoRedirect(http.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

def request(endpoint, method="GET", body=None, headers=None):
    req = http.Request(endpoint, data=body, headers=headers or {}, method=method)
    with http.build_opener(NoRedirect()).open(req, timeout=180) as res:
        return res.headers, res.read()

def decode(response):
    return json.loads(response[1])

def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()

def validate_remote(remote, name, size, sha, folder):
    if not (remote.get("id") and remote.get("name") == name
            and remote.get("size") == str(size)
            and remote.get("sha256Checksum") == sha
            and remote.get("parents") == [folder]
            and remote.get("shared") is False and remote.get("trashed") is False):
        raise RuntimeError("Drive verification failed")

def validate_folder_id(folder):
    if not isinstance(folder,str) or not re.fullmatch(r"[A-Za-z0-9_-]{15,150}",folder):
        raise ValueError("Expected an explicit Drive folder ID")
    return folder

def verify_folder(token, folder, send=request):
    validate_folder_id(folder)
    auth = {"Authorization": "Bearer " + token}
    check = decode(send(DRIVE+"/"+folder+"?fields=id,mimeType,shared,trashed,capabilities(canAddChildren)", headers=auth))
    if not (check.get("id")==folder and check.get("mimeType")=="application/vnd.google-apps.folder"
            and check.get("shared") is False and check.get("trashed") is False
            and check.get("capabilities",{}).get("canAddChildren") is True):
        raise RuntimeError("Destination is not a verified private writable folder")

def upload(path, token, folder, send=request, *, purpose="backup"):
    validate_folder_id(folder)
    patterns = {"backup": r"pesse-\d{8}-\d{6}\.tar\.gz\.age",
                "preflight": r"pesse-preflight-\d{8}-\d{6}\.txt\.age"}
    if purpose not in patterns or not re.fullmatch(patterns[purpose], path.name):
        raise ValueError("Invalid backup name")
    size = path.stat().st_size
    if not 0 < size <= 50_000_000:
        raise ValueError("Encrypted archive exceeds initial 50 MB safety limit")
    with path.open("rb") as stream:
        if stream.read(len(b"age-encryption.org/v1\n")) != b"age-encryption.org/v1\n":
            raise ValueError("Not an age archive")
    sha = digest(path)
    auth = {"Authorization": "Bearer " + token}
    verify_folder(token,folder,send)
    metadata = json.dumps({"name":path.name,"parents":[folder],"mimeType":MIME,
                           "appProperties":{("pesseBackup" if purpose=="backup" else "pessePreflight"):"v1","sha256":sha}}).encode()
    headers, _ = send(UPLOAD+"?uploadType=resumable&fields="+FIELDS, "POST", metadata,
                     {**auth,"Content-Type":"application/json","X-Upload-Content-Type":MIME,
                      "X-Upload-Content-Length":str(size)})
    session = headers.get("Location","")
    parts = url.urlsplit(session)
    if parts.scheme!="https" or parts.netloc!="www.googleapis.com" or parts.path!="/upload/drive/v3/files":
        raise RuntimeError("Unexpected upload endpoint")
    with path.open("rb") as stream:
        result = decode(send(session,"PUT",stream,{**auth,"Content-Type":MIME,"Content-Length":str(size)}))
    validate_remote(result,path.name,size,sha,folder)
    # Independent metadata read; no cleanup or replacement on failure.
    remote = decode(send(DRIVE+"/"+url.quote(result["id"],safe="")+"?fields="+FIELDS,headers=auth))
    validate_remote(remote,path.name,size,sha,folder)
    return remote["id"],sha

def refresh_token(env):
    body=url.urlencode({"client_id":env["PESSE_DRIVE_CLIENT_ID"],
        "client_secret":env["PESSE_DRIVE_CLIENT_SECRET"],
        "refresh_token":env["PESSE_DRIVE_REFRESH_TOKEN"],
        "grant_type":"refresh_token"}).encode()
    grant=decode(request("https://oauth2.googleapis.com/token","POST",body,
                         {"Content-Type":"application/x-www-form-urlencoded"}))
    if grant.get("token_type","").lower() != "bearer" or (
            "scope" in grant and set(grant["scope"].split()) != {"https://www.googleapis.com/auth/drive.file"}):
        raise ValueError("Unexpected Drive token or scope")
    token=grant["access_token"]
    if not token or "\n" in token: raise ValueError("Invalid token")
    return token

def run(args, env=None):
    # Never print child commands, arguments, output or exception payloads.
    subprocess.run(args,cwd=ROOT,env=storage.child_env() if env is None else env,check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=900)

def snapshot(uri):
    # Read only aggregate counts and policy definitions, kept inside the encrypted file.
    sql = """
        SELECT json_build_object(
          'counts', json_build_object(
            'public.articles', (SELECT count(*) FROM public.articles),
            'public.editor_roles', (SELECT count(*) FROM public.editor_roles),
            'public.categories', (SELECT count(*) FROM public.categories),
            'auth.users', (SELECT count(*) FROM auth.users)),
          'storage_policies', (SELECT json_agg(p ORDER BY tablename,policyname)
                               FROM pg_policies p WHERE schemaname='storage'));
    """
    return json.loads(subprocess.check_output(
        ["psql","-X","-w","-A","-t","-v","ON_ERROR_STOP=1","-c",sql],
        env=storage.connection(uri), stderr=subprocess.DEVNULL, timeout=60))

def verify_rows(path, expected):
    # pg_dump --use-copy escapes newlines in field data. Count only COPY records.
    found = {}
    current = None
    with path.open("rb") as stream:
        for line in stream:
            if current is not None:
                if line.rstrip(b"\r\n") == b"\\.":
                    current = None
                elif current in expected:
                    found[current] += 1
                continue
            match = re.match(rb'^COPY (\S+) .* FROM stdin;\s*$', line)
            if match:
                current = match[1].replace(b'"', b'').decode("utf-8")
                if current in expected:
                    if current in found:
                        raise RuntimeError("Duplicate COPY section")
                    found[current] = 0
    if not expected or current is not None or found != expected:
        raise RuntimeError("Incomplete SQL export")

def stage(name):
    # Only fixed stages go to the public Actions log, never arguments or exception text.
    print("Backup stage: " + name, flush=True)

def backup(env):
    required=("PESSE_SUPABASE_URL","PESSE_SUPABASE_SECRET_KEY","PESSE_AGE_RECIPIENT",
              "PESSE_DRIVE_CLIENT_ID","PESSE_DRIVE_CLIENT_SECRET","PESSE_DRIVE_REFRESH_TOKEN","PESSE_DRIVE_FOLDER_ID")
    if env.get("PESSE_BACKUP_ENABLE")!="true" or any(not env.get(k) for k in required):
        raise ValueError("Backup disabled or configuration incomplete")
    db_url = storage.configured_uri(env)
    if not re.fullmatch(r"sb_secret_[A-Za-z0-9_-]+",env["PESSE_SUPABASE_SECRET_KEY"]):
        raise ValueError("Expected dedicated modern Supabase secret key")
    if env["PESSE_SUPABASE_URL"] != storage.ENDPOINT:
        raise ValueError("Unexpected Supabase project")
    if not re.fullmatch(r"age1[0-9a-z]+",env["PESSE_AGE_RECIPIENT"]):
        raise ValueError("Expected public age recipient")
    # Fail before accessing Supabase if the configured Drive destination is invalid.
    folder=validate_folder_id(env["PESSE_DRIVE_FOLDER_ID"])
    stage("Drive access")
    token=refresh_token(env)
    verify_folder(token,folder)
    # Require the installed CLI to support the pinned dump interface.
    help_text=subprocess.check_output(["supabase","db","dump","--help"],text=True,stderr=subprocess.DEVNULL,env=storage.child_env(),timeout=30)
    flag="--db-url" if "--db-url" in help_text else None
    if not flag: raise RuntimeError("Unsupported Supabase CLI")
    os.umask(0o077)
    stamp=dt.datetime.now(dt.timezone.utc).strftime("%Y%m%d-%H%M%S")
    with tempfile.TemporaryDirectory(prefix="pesse-backup-") as tmp:
        base=Path(tmp); work=base/"data"; work.mkdir()
        # Test the public recipient before reading from the database.
        run(["age","-r",env["PESSE_AGE_RECIPIENT"],"-o",str(base/"probe.age"),os.devnull])
        stage("inventory")
        plan = storage.inventory(db_url)
        baseline = snapshot(db_url)
        dbargs=["supabase","db","dump",flag,db_url]
        for name,opts in [("roles.sql",["--role-only"]),("schema.sql",[]),
                          ("data.sql",["--use-copy","--data-only","-x","storage.buckets_vectors","-x","storage.vector_indexes"])]:
            stage(name)
            run(dbargs+["-f",str(work/name)]+opts)
        stage("SQL completeness")
        verify_rows(work/"data.sql", baseline["counts"])
        stage("Storage download")
        storage.copy_storage(work, plan, env["PESSE_SUPABASE_SECRET_KEY"])
        stage("consistency")
        storage.check_snapshot(plan, storage.inventory(db_url))
        if baseline != snapshot(db_url):
            raise RuntimeError("Database counts or policies changed during export")
        (work/"recovery.json").write_text(json.dumps(baseline), encoding="utf-8")
        checksums = {n:digest(work/n) for n in ("roles.sql","schema.sql","data.sql","storage-manifest.json","recovery.json")}
        (work/"backup-info.json").write_text(json.dumps({"created_utc":stamp,
            "scope":"logical dump and storage; not atomic", "sha256":checksums}))
        run(["node","scripts/verify-backup.mjs",str(work)])
        stage("encryption")
        archive=base/"plain.tar.gz"; encrypted=base/("pesse-"+stamp+".tar.gz.age")
        run(["tar","-czf",str(archive),"-C",str(work),"."])
        run(["age","-r",env["PESSE_AGE_RECIPIENT"],"-o",str(encrypted),str(archive)])
        stage("encrypted upload and verification")
        file_id, sha = upload(encrypted,token,folder)
        record = {"status":"verified-upload","created_utc":stamp,"bytes":encrypted.stat().st_size,"sha256":sha}
        # Runner summary contains no account identifiers, paths or credentials.
        if env.get("GITHUB_STEP_SUMMARY"):
            with open(env["GITHUB_STEP_SUMMARY"],"a",encoding="utf-8") as f:
                f.write("### Backup verified\n\n"+json.dumps(record)+"\n")
        print(json.dumps(record))
    print("Encrypted backup uploaded and verified.")

if __name__=="__main__":
    try:
        backup(os.environ.copy())
    except Exception as exc:
        print("Backup failed safely ("+type(exc).__name__+"). No prior copies deleted.",file=sys.stderr)
        sys.exit(1)
