import importlib.util
from pathlib import Path
import tempfile
import unittest
import json
import hashlib
spec=importlib.util.spec_from_file_location("cloud",Path(__file__).with_name("backup-cloud.py"))
cloud=importlib.util.module_from_spec(spec); spec.loader.exec_module(cloud)

FIXTURE_FOLDER = "test-folder-id-0123456789"

class Transport(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/"pesse-20261209-060000.tar.gz.age"
        self.path.write_bytes(b"age-encryption.org/v1\nsynthetic ciphertext")
        self.remote={"id":"test-id","name":self.path.name,"size":str(self.path.stat().st_size),
                     "sha256Checksum":hashlib.sha256(self.path.read_bytes()).hexdigest(),
                     "parents":[FIXTURE_FOLDER],"shared":False,"trashed":False}
        self.folder={"id":FIXTURE_FOLDER,"mimeType":"application/vnd.google-apps.folder",
                     "shared":False,"trashed":False,"capabilities":{"canAddChildren":True}}
        self.session=cloud.UPLOAD+"?upload_id=fake"
        self.calls=[]
    def send(self, endpoint, method="GET", body=None, headers=None):
        self.calls.append(method)
        self.assertEqual(headers["Authorization"],"Bearer fake-token")
        if endpoint.startswith(cloud.DRIVE+"/"+FIXTURE_FOLDER+"?"):
            return {},json.dumps(self.folder).encode()
        if method=="POST":
            self.assertEqual(json.loads(body)["parents"],[FIXTURE_FOLDER])
            return {"Location":self.session},b""
        if method=="PUT":
            self.assertEqual(body.read(),self.path.read_bytes())
            self.assertEqual(headers["Content-Length"],str(self.path.stat().st_size))
            return {},json.dumps(self.remote).encode()
        return {},json.dumps(self.remote).encode()
    def test_verified_upload(self):
        self.assertEqual(cloud.upload(self.path,"fake-token",FIXTURE_FOLDER,send=self.send)[0],"test-id")
        self.assertEqual(self.calls,["GET","POST","PUT","GET"])
    def test_synthetic_upload_is_not_a_backup(self):
        self.path=self.path.with_name("pesse-preflight-20261227-220000.txt.age")
        self.path.write_bytes(b"age-encryption.org/v1\nsynthetic ciphertext")
        self.remote.update(name=self.path.name, size=str(self.path.stat().st_size),
                           sha256Checksum=hashlib.sha256(self.path.read_bytes()).hexdigest())
        original=self.send
        def send(endpoint, method="GET", body=None, headers=None):
            if method=="POST":
                props=json.loads(body)["appProperties"]
                self.assertEqual(props["pessePreflight"],"v1")
                self.assertNotIn("pesseBackup",props)
            return original(endpoint,method,body,headers)
        with self.assertRaises(ValueError):
            cloud.upload(self.path,"fake-token",FIXTURE_FOLDER,send=send)
        self.assertEqual(cloud.upload(self.path,"fake-token",FIXTURE_FOLDER,send=send,purpose="preflight")[0],"test-id")
    def test_no_plaintext(self):
        self.path.write_bytes(b"private unencrypted information")
        with self.assertRaises(ValueError):
            cloud.upload(self.path,"fake-token",FIXTURE_FOLDER,send=self.send)
        self.assertEqual(self.calls,[])
    def test_wrong_hash(self):
        self.remote["sha256Checksum"]="0"*64
        with self.assertRaises(RuntimeError):
            cloud.upload(self.path,"fake-token",FIXTURE_FOLDER,send=self.send)
    def test_shared_folder(self):
        self.folder["shared"]=True
        with self.assertRaises(RuntimeError):
            cloud.upload(self.path,"fake-token",FIXTURE_FOLDER,send=self.send)
        self.assertEqual(self.calls,["GET"])
    def test_untrusted_upload_url(self):
        self.session="https://example.com/upload"
        with self.assertRaises(RuntimeError):
            cloud.upload(self.path,"fake-token",FIXTURE_FOLDER,send=self.send)
        self.assertEqual(self.calls,["GET","POST"])
    def test_invalid_folder_rejected_before_request(self):
        for folder in ("", "../root", "https://drive.google.com/drive/folders/123", None):
            with self.subTest(folder=folder), self.assertRaises(ValueError):
                cloud.upload(self.path,"fake-token",folder,send=self.send)
        self.assertEqual(self.calls,[])
    def test_folder_required(self):
        with self.assertRaises(TypeError):
            cloud.upload(self.path,"fake-token",send=self.send)
        self.assertEqual(self.calls,[])
    def test_disabled_by_default(self):
        with self.assertRaises(ValueError):
            cloud.backup({})
class Preflight(unittest.TestCase):
    def setUp(self):
        from unittest.mock import patch
        pspec=importlib.util.spec_from_file_location("preflight",Path(__file__).with_name("preflight-cloud.py"))
        self.probe=importlib.util.module_from_spec(pspec); pspec.loader.exec_module(self.probe)
        self.env={"PESSE_BACKUP_ENABLE":"false","PESSE_DB_URL":"mock","PESSE_SUPABASE_URL":self.probe.storage.ENDPOINT,
                  "PESSE_SUPABASE_SECRET_KEY":"sb_secret_mock","PESSE_AGE_RECIPIENT":"age1mock","PESSE_DRIVE_CLIENT_ID":"mock",
                  "PESSE_DRIVE_CLIENT_SECRET":"mock","PESSE_DRIVE_REFRESH_TOKEN":"mock","PESSE_DRIVE_FOLDER_ID":FIXTURE_FOLDER}
        self.patch=patch
    def test_enabled_backup_rejected_before_any_network(self):
        self.env["PESSE_BACKUP_ENABLE"]="true"
        with self.patch.object(self.probe.cloud,"request") as network:
            with self.assertRaises(ValueError): self.probe.preflight(self.env)
            network.assert_not_called()
    def test_unexpected_oauth_scope_rejected_before_database(self):
        reply=({},json.dumps({"access_token":"mock","token_type":"Bearer","scope":"https://www.googleapis.com/auth/drive"}).encode())
        with self.patch.object(self.probe.cloud,"request",return_value=reply), self.patch.object(self.probe.storage,"inventory") as inventory:
            with self.assertRaises(ValueError): self.probe.preflight(self.env)
            inventory.assert_not_called()
    def test_safe_database_validation_diagnostic(self):
        from contextlib import redirect_stdout
        from io import StringIO
        out=StringIO()
        reply=({},json.dumps({"access_token":"mock","token_type":"Bearer","scope":"https://www.googleapis.com/auth/drive.file"}).encode())
        with self.patch.object(self.probe.cloud,"request",return_value=reply), self.patch.object(self.probe.cloud,"verify_folder"), self.patch.object(self.probe.storage,"inventory",side_effect=self.probe.storage.ConnectionConfigError("DB_URI_HOST")), redirect_stdout(out):
            with self.assertRaises(self.probe.storage.ConnectionConfigError): self.probe.preflight(self.env)
        self.assertIn("DB_URI_HOST",out.getvalue())
        self.assertNotIn("mock",out.getvalue())
    def test_synthetic_only(self):
        del self.env["PESSE_DB_URL"]
        self.env["PESSE_DB_PASSWORD"] = "synthetic:@%#password"
        renewal=({},json.dumps({"access_token":"mock","token_type":"Bearer","scope":"https://www.googleapis.com/auth/drive.file"}).encode())
        buckets=({},json.dumps([{"id":"photos"}]).encode())
        def encrypt(args):
            self.assertEqual(args[0],"age")
            self.assertIn("synthetic connectivity test",Path(args[-1]).read_text())
            Path(args[-2]).write_bytes(b"age-encryption.org/v1\nsynthetic")
        def upload(path,token,folder,*,purpose):
            self.assertEqual(purpose,"preflight")
            self.assertTrue(path.name.startswith("pesse-preflight-"))
            return "mock","a"*64
        with self.patch.object(self.probe.cloud,"request",side_effect=[renewal,buckets]) as req, self.patch.object(self.probe.cloud,"verify_folder"), self.patch.object(self.probe.storage,"inventory",return_value={"buckets":[{"name":"photos"}]}) as inv, self.patch.object(self.probe.cloud,"run",side_effect=encrypt), self.patch.object(self.probe.cloud,"upload",side_effect=upload):
            self.probe.preflight(self.env)
            self.assertEqual(req.call_count,2)
            inv.assert_called_once_with(self.probe.storage.configured_uri(self.env))

class ExportChecks(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/"data.sql"
        self.sql=(b'COPY "public"."articles" ("id","title") FROM stdin;\n'
                  b'1\tTitle\\nsecond line\n\\.\n'
                  b'COPY auth.users (id) FROM stdin;\n\\.\n')
        self.expected={"public.articles":1,"auth.users":0}

    def test_quoted_copy_empty_table_and_escaped_newline(self):
        self.path.write_bytes(self.sql)
        cloud.verify_rows(self.path,self.expected)

    def test_wrong_count_missing_duplicate_and_truncated_copy(self):
        for content in (self.sql.replace(b'1\tTitle',b'2\tAnother\n1\tTitle'),
                        self.sql.split(b'COPY auth')[0],self.sql*2,self.sql[:-3]):
            with self.subTest(content=content), self.assertRaises(RuntimeError):
                self.path.write_bytes(content)
                cloud.verify_rows(self.path,self.expected)

    def test_broad_scope_blocks_real_export(self):
        from unittest.mock import patch
        response=({},json.dumps({"access_token":"mock","token_type":"bearer",
                                 "scope":"https://www.googleapis.com/auth/drive"}).encode())
        env={key:"mock" for key in ("PESSE_DRIVE_CLIENT_ID","PESSE_DRIVE_CLIENT_SECRET","PESSE_DRIVE_REFRESH_TOKEN")}
        with patch.object(cloud,"request",return_value=response), self.assertRaises(ValueError):
            cloud.refresh_token(env)

    def test_full_pipeline_without_network(self):
        import subprocess, tarfile, shutil
        from unittest.mock import patch
        from contextlib import ExitStack
        env={"PESSE_BACKUP_ENABLE":"true","PESSE_DB_PASSWORD":"synthetic",
             "PESSE_SUPABASE_URL":cloud.storage.ENDPOINT,"PESSE_SUPABASE_SECRET_KEY":"sb_secret_mock",
             "PESSE_AGE_RECIPIENT":"age1mock","PESSE_DRIVE_CLIENT_ID":"mock",
             "PESSE_DRIVE_CLIENT_SECRET":"mock","PESSE_DRIVE_REFRESH_TOKEN":"mock",
             "PESSE_DRIVE_FOLDER_ID":FIXTURE_FOLDER}
        def run(args):
            if args[0]=="supabase":
                path=Path(args[args.index("-f")+1])
                path.write_bytes(self.sql if path.name=="data.sql" else b"-- synthetic")
            elif args[0]=="age":
                if args[-1]!=cloud.os.devnull:
                    shutil.copyfile(args[-1],args[-2])
            else:
                self.assertIn(args[0],["node","tar"])
                subprocess.run(args,check=True,stdout=subprocess.DEVNULL)
        def populate(work,plan,key):
            folder=work/"storage"/"images"
            folder.mkdir(parents=True)
            (folder/"test").write_bytes(b"abc")
            (work/"storage-manifest.json").write_text(json.dumps({"buckets":[{"name":"images","public":True}],
                "files":[{"bucket":"images","path":"test","bytes":3,"sha256":hashlib.sha256(b"abc").hexdigest()}]}))
        def upload(path,token,folder):
            with tarfile.open(path) as archive:
                info=json.load(archive.extractfile("./backup-info.json"))
                self.assertEqual(len(info["sha256"]),5)
                for name,sha in info["sha256"].items():
                    self.assertEqual(hashlib.sha256(archive.extractfile("./"+name).read()).hexdigest(),sha)
            return "fixture",cloud.digest(path)
        with ExitStack() as stack:
            for obj,attr,kwargs in [
                (cloud,"refresh_token",dict(return_value="fake")),
                (cloud,"verify_folder",{}),
                (cloud.storage,"inventory",dict(return_value={})),
                (cloud.storage,"copy_storage",dict(side_effect=populate)),
                (cloud,"snapshot",dict(return_value={"counts":self.expected,"storage_policies":[]})),
                (cloud.subprocess,"check_output",dict(return_value="--db-url")),
                (cloud,"run",dict(side_effect=run))]:
                stack.enter_context(patch.object(obj,attr,**kwargs))
            with patch.object(cloud,"upload",side_effect=upload) as sent:
                previous=cloud.os.umask(0o077)
                try:
                    cloud.backup(env)
                    sent.assert_called_once()
                    sent.reset_mock()
                    cloud.snapshot.side_effect=[{"counts":self.expected},{"counts":{}}]
                    with self.assertRaises(RuntimeError):
                        cloud.backup(env)
                    sent.assert_not_called()
                finally:
                    cloud.os.umask(previous)

if __name__=="__main__":
    unittest.main()
