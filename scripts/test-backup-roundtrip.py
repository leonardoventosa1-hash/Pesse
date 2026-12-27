import importlib.util
from pathlib import Path
import json, subprocess, tempfile, os
spec=importlib.util.spec_from_file_location("cloud",Path(__file__).with_name("backup-cloud.py"))
cloud=importlib.util.module_from_spec(spec); spec.loader.exec_module(cloud)
root=Path(__file__).resolve().parent.parent
FIXTURE_FOLDER = "test-folder-id-0123456789"
def run(*args):
    subprocess.run(args,check=True,cwd=root)
with tempfile.TemporaryDirectory(prefix="pesse-synthetic-") as tmp:
    p=Path(tmp); source=p/"source"; source.mkdir()
    if not os.environ.get("PGHOST","").startswith("/tmp/pesse-test."):
        raise RuntimeError("Use the disposable cluster wrapper")
    if os.getenv("PGUSER") != "pesse_fixture" or os.getenv("PGPORT") != "55437":
        raise RuntimeError("Use the disposable cluster wrapper")
    run("createdb", "pesse_source")
    run("createdb", "pesse_recovered")
    def sql(database, query):
        return subprocess.check_output(["psql","-X","-v","ON_ERROR_STOP=1","-At","-d",database,"-c",query],text=True)
    sql("pesse_source", '''
        create role mock_editor nologin;
        create table editors(id integer primary key, name text not null);
        create table articles(id integer primary key, editor_id integer references editors(id), title text, cover text);
        insert into editors values (1,'Synthetic editor');
        insert into articles values (1,1,'Noticia de prueba ñ','news-images/fixture.svg');
        alter table articles enable row level security;
        create policy sample on articles for select to mock_editor using (true);
        grant select on articles to mock_editor;
    ''')
    def snapshot(dbname):
        return sql(dbname, '''
          select a.id,e.name,a.title,a.cover,c.relrowsecurity,
                 has_table_privilege('mock_editor','articles','select'),p.policyname
          from articles a join editors e on e.id=a.editor_id
          join pg_class c on c.oid='public.articles'::regclass
          join pg_policies p on p.tablename=c.relname and p.schemaname='public'
          order by a.id;
        ''')
    expected=snapshot("pesse_source")
    assert "fixture.svg|t|t|sample" in expected
    for name,flag in (("schema.sql","--schema-only"),("data.sql","--data-only")):
        run("pg_dump", flag, "-d", "pesse_source", "-f", str(source/name))
    (source/"roles.sql").write_text("create role mock_editor nologin;\n")
    run("dropdb", "pesse_source")
    sql("postgres", "drop role mock_editor")
    image=source/"storage"/"news-images"/"fixture.svg"; image.parent.mkdir(parents=True)
    image.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="1" height="1"><rect width="1" height="1"/></svg>')
    (source/"storage-manifest.json").write_text(json.dumps({"buckets":[{"name":"news-images","public":True}],"files":[{"bucket":"news-images","path":"fixture.svg","bytes":image.stat().st_size,"sha256":cloud.digest(image)}]}))
    run("node","scripts/verify-backup.mjs",str(source))
    key=p/"ephemeral-key"; run("age-keygen","-o",str(key))
    recipient=subprocess.check_output(["age-keygen","-y",str(key)],text=True).strip()
    assert recipient.startswith("age1pq1"), "Expected a post-quantum hybrid recipient"
    archive=p/"plain.tar.gz"; encrypted=p/"pesse-20261209-060000.tar.gz.age"
    run("tar","-czf",str(archive),"-C",str(source),".")
    run("age","-r",recipient,"-o",str(encrypted),str(archive))
    remote=p/"mock-drive.age"
    meta={"id":"synthetic-id","name":encrypted.name,"size":str(encrypted.stat().st_size),"sha256Checksum":cloud.digest(encrypted),"parents":[FIXTURE_FOLDER],"shared":False,"trashed":False}
    def send(endpoint,method="GET",body=None,headers=None):
        assert headers["Authorization"]=="Bearer fictional-token"
        if endpoint.startswith(cloud.DRIVE+"/"+FIXTURE_FOLDER+"?"):
            return {},json.dumps({"id":FIXTURE_FOLDER,"mimeType":"application/vnd.google-apps.folder","shared":False,"trashed":False,"capabilities":{"canAddChildren":True}}).encode()
        if method=="POST":
            return {"Location":cloud.UPLOAD+"?upload_id=fixture"},b""
        if method=="PUT":
            remote.write_bytes(body.read())
        assert cloud.digest(remote)==meta["sha256Checksum"]
        return {},json.dumps(meta).encode()
    cloud.upload(encrypted,"fictional-token",FIXTURE_FOLDER,send=send)
    recovered=p/"restored"; recovered.mkdir()
    run("age","-d","-i",str(key),"-o",str(p/"restored.tar.gz"),str(remote))
    run("tar","-xzf",str(p/"restored.tar.gz"),"-C",str(recovered))
    run("node","scripts/verify-backup.mjs",str(recovered))
    for name in ("roles.sql","schema.sql","data.sql"):
        run("psql","-X","-v","ON_ERROR_STOP=1","-d","pesse_recovered","-f",str(recovered/name))
    assert snapshot("pesse_recovered")==expected
    assert cloud.digest(recovered/"storage/news-images/fixture.svg")==cloud.digest(image)
    print("Synthetic PostgreSQL, RLS, permissions, Storage, age, mock Drive and recovery roundtrip verified.")
