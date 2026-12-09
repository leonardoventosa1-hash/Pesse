import importlib.util
from pathlib import Path
import hashlib, json, subprocess, tempfile, sqlite3, os
spec=importlib.util.spec_from_file_location("cloud",Path(__file__).with_name("backup-cloud.py"))
cloud=importlib.util.module_from_spec(spec); spec.loader.exec_module(cloud)
root=Path(__file__).resolve().parent.parent
def run(*args):
    subprocess.run(args,check=True,cwd=root)
with tempfile.TemporaryDirectory(prefix="pesse-synthetic-") as tmp:
    p=Path(tmp); source=p/"source"; source.mkdir()
    # Actual isolated SQL roundtrip; SQLite fixture is not a Supabase compatibility test.
    with sqlite3.connect(p/"fixture.db") as db:
        db.executescript("CREATE TABLE articles(id INTEGER PRIMARY KEY,title TEXT); INSERT INTO articles VALUES(1,'Fictional news'); CREATE TABLE editors(id INTEGER PRIMARY KEY,name TEXT); INSERT INTO editors VALUES(1,'Synthetic editor');")
        expected=list(db.execute("SELECT * FROM articles"))+list(db.execute("SELECT * FROM editors"))
        dump="\n".join(db.iterdump())
    (source/"data.sql").write_text(dump)
    (source/"roles.sql").write_text("-- synthetic roles placeholder\n")
    (source/"schema.sql").write_text("-- synthetic schema included in data.sql\n")
    image=source/"storage"/"news-images"/"fixture.svg"; image.parent.mkdir(parents=True)
    image.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="1" height="1"><rect width="1" height="1"/></svg>')
    (source/"storage-manifest.json").write_text(json.dumps({"buckets":[{"name":"news-images","public":True}],"files":[{"bucket":"news-images","path":"fixture.svg","bytes":image.stat().st_size,"sha256":cloud.digest(image)}]}))
    run("node","scripts/verify-backup.mjs",str(source))
    key=p/"ephemeral-key"; run("age-keygen","-o",str(key))
    recipient=subprocess.check_output(["age-keygen","-y",str(key)],text=True).strip()
    archive=p/"plain.tar.gz"; encrypted=p/"pesse-20261209-060000.tar.gz.age"
    run("tar","-czf",str(archive),"-C",str(source),".")
    run("age","-r",recipient,"-o",str(encrypted),str(archive))
    remote=p/"mock-drive.age"
    meta={"id":"synthetic-id","name":encrypted.name,"size":str(encrypted.stat().st_size),"sha256Checksum":cloud.digest(encrypted),"parents":[cloud.FOLDER],"shared":False,"trashed":False}
    def send(endpoint,method="GET",body=None,headers=None):
        assert headers["Authorization"]=="Bearer fictional-token"
        if endpoint.startswith(cloud.DRIVE+"/"+cloud.FOLDER+"?"):
            return {},json.dumps({"id":cloud.FOLDER,"mimeType":"application/vnd.google-apps.folder","shared":False,"trashed":False,"capabilities":{"canAddChildren":True}}).encode()
        if method=="POST":
            return {"Location":cloud.UPLOAD+"?upload_id=fixture"},b""
        if method=="PUT":
            remote.write_bytes(body.read())
        assert cloud.digest(remote)==meta["sha256Checksum"]
        return {},json.dumps(meta).encode()
    cloud.upload(encrypted,"fictional-token",send=send)
    recovered=p/"restored"; recovered.mkdir()
    run("age","-d","-i",str(key),"-o",str(p/"restored.tar.gz"),str(remote))
    run("tar","-xzf",str(p/"restored.tar.gz"),"-C",str(recovered))
    run("node","scripts/verify-backup.mjs",str(recovered))
    with sqlite3.connect(p/"restored.db") as db:
        db.executescript((recovered/"data.sql").read_text())
        actual=list(db.execute("SELECT * FROM articles"))+list(db.execute("SELECT * FROM editors"))
    assert actual==expected
    assert cloud.digest(recovered/"storage/news-images/fixture.svg")==cloud.digest(image)
    print("Synthetic SQL, Storage, age, mock Drive and recovery roundtrip verified.")
