import importlib.util
from pathlib import Path
import tempfile
import unittest
import json
import hashlib
spec=importlib.util.spec_from_file_location("cloud",Path(__file__).with_name("backup-cloud.py"))
cloud=importlib.util.module_from_spec(spec); spec.loader.exec_module(cloud)

class Transport(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/"pesse-20261209-060000.tar.gz.age"
        self.path.write_bytes(b"age-encryption.org/v1\nsynthetic ciphertext")
        self.remote={"id":"test-id","name":self.path.name,"size":str(self.path.stat().st_size),
                     "sha256Checksum":hashlib.sha256(self.path.read_bytes()).hexdigest(),
                     "parents":[cloud.FOLDER],"shared":False,"trashed":False}
        self.folder={"id":cloud.FOLDER,"mimeType":"application/vnd.google-apps.folder",
                     "shared":False,"trashed":False,"capabilities":{"canAddChildren":True}}
        self.session=cloud.UPLOAD+"?upload_id=fake"
        self.calls=[]
    def send(self, endpoint, method="GET", body=None, headers=None):
        self.calls.append(method)
        self.assertEqual(headers["Authorization"],"Bearer fake-token")
        if endpoint.startswith(cloud.DRIVE+"/"+cloud.FOLDER+"?"):
            return {},json.dumps(self.folder).encode()
        if method=="POST":
            self.assertEqual(json.loads(body)["parents"],[cloud.FOLDER])
            return {"Location":self.session},b""
        if method=="PUT":
            self.assertEqual(body.read(),self.path.read_bytes())
            self.assertEqual(headers["Content-Length"],str(self.path.stat().st_size))
            return {},json.dumps(self.remote).encode()
        return {},json.dumps(self.remote).encode()
    def test_verified_upload(self):
        self.assertEqual(cloud.upload(self.path,"fake-token",send=self.send)[0],"test-id")
        self.assertEqual(self.calls,["GET","POST","PUT","GET"])
    def test_no_plaintext(self):
        self.path.write_bytes(b"private unencrypted information")
        with self.assertRaises(ValueError):
            cloud.upload(self.path,"fake-token",send=self.send)
        self.assertEqual(self.calls,[])
    def test_wrong_hash(self):
        self.remote["sha256Checksum"]="0"*64
        with self.assertRaises(RuntimeError):
            cloud.upload(self.path,"fake-token",send=self.send)
    def test_shared_folder(self):
        self.folder["shared"]=True
        with self.assertRaises(RuntimeError):
            cloud.upload(self.path,"fake-token",send=self.send)
        self.assertEqual(self.calls,["GET"])
    def test_untrusted_upload_url(self):
        self.session="https://example.com/upload"
        with self.assertRaises(RuntimeError):
            cloud.upload(self.path,"fake-token",send=self.send)
        self.assertEqual(self.calls,["GET","POST"])
    def test_disabled_by_default(self):
        with self.assertRaises(ValueError):
            cloud.backup({})
if __name__=="__main__":
    unittest.main()
