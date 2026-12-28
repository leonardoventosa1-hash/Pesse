import hashlib
from io import BytesIO
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
import backup_storage_cloud as storage

class Response(BytesIO):
    status = 200
    headers = {}

class CloudStorage(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.item = {'bucket':'images', 'path':'fotos/a b#ñ.jpg', 'version':'v1', 'bytes':3}
        self.plan = {'buckets':[{'name':'images','public':True}], 'files':[self.item]}

    def test_download_and_verify(self):
        def fetch(request):
            self.assertEqual(request.full_url, storage.ENDPOINT + '/storage/v1/object/authenticated/images/fotos/a%20b%23%C3%B1.jpg')
            self.assertEqual(request.get_header('Apikey'), 'sb_secret_synthetic')
            self.assertIsNone(request.get_header('Authorization'))
            return Response(b'abc')
        storage.copy_storage(self.root, self.plan, 'sb_secret_synthetic', fetch)
        item = json.loads((self.root/'storage-manifest.json').read_text())['files'][0]
        self.assertEqual(item['sha256'],hashlib.sha256(b'abc').hexdigest())
        for name in ('roles.sql', 'data.sql', 'schema.sql'):
            (self.root/name).write_text('select 1;')
        subprocess.run(['node','scripts/verify-backup.mjs',str(self.root)],check=True)
        (self.root/'storage/images'/self.item['path']).write_bytes(b'xyz')
        self.assertNotEqual(subprocess.run(['node','scripts/verify-backup.mjs',str(self.root)],
                                            capture_output=True).returncode,0)

    def test_cloud_sql_tampering(self):
        for name in ("roles.sql","data.sql","schema.sql","recovery.json"):
            (self.root/name).write_text("fixture")
        (self.root/"storage-manifest.json").write_text(json.dumps({"files":[],"buckets":[]}))
        hashes={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in self.root.iterdir()}
        (self.root/"backup-info.json").write_text(json.dumps({"sha256":hashes}))
        verify=["node","scripts/verify-backup.mjs",str(self.root)]
        subprocess.run(verify,capture_output=True,check=True)
        (self.root/"data.sql").write_text("changed")
        self.assertNotEqual(subprocess.run(verify,capture_output=True).returncode,0)

    def test_over_budget_before_network(self):
        self.item['bytes'] = storage.MAX_BYTES + 1
        with self.assertRaises(ValueError):
            storage.copy_storage(self.root, self.plan, 'sb_secret_synthetic', lambda _: self.fail('requested'))

    def test_short_stream(self):
        with self.assertRaises(ValueError):
            storage.copy_storage(self.root, self.plan, 'sb_secret_synthetic', lambda _: Response(b'ab'))
        self.assertFalse((self.root/'storage-manifest.json').exists())

    def test_long_stream(self):
        with self.assertRaises(ValueError):
            storage.copy_storage(self.root, self.plan, 'sb_secret_synthetic', lambda _: Response(b'abcd'))

    def test_inventory_changed(self):
        with self.assertRaises(RuntimeError):
            storage.check_snapshot(self.plan,dict(self.plan, files=[dict(self.item, version='v2')]))

    def test_duplicates_and_missing_objects(self):
        for files in (None, [], [self.item,self.item], [dict(self.item,bytes=None)]):
            with self.assertRaises(ValueError):
                storage.validate(dict(self.plan,files=files))

    def test_names(self):
        for path in ['../x', 'x/../z', '/root', 'x//y', 'C:/x', r'x\y', 'a\0b']:
            with self.assertRaises(ValueError):
                storage.validate(dict(self.plan, files=[dict(self.item,path=path)]))

    def test_connection_diagnostics_do_not_expose_secret(self):
        host=f'db.{storage.PROJECT}.supabase.co'
        pool=f'aws-0-us-west-2.pooler.supabase.com'
        base=f'postgresql://postgres:synthetic@{host}:5432/postgres'
        cases=[(base.replace('postgresql:', 'https:'),'DB_URI_SCHEME'),
               (base.replace(host,'example.org'),'DB_URI_HOST'),
               (f'postgresql://wrong:synthetic@{pool}:5432/postgres','DB_URI_POOLER_USER'),
               (base.replace(':5432', ':6543'),'DB_URI_PORT'),
               (base.replace(':5432', ':bad'),'DB_URI_PARSE'),
               (base.replace('/postgres', '/wrong'),'DB_URI_DATABASE'),
               (base.replace(':synthetic',''),'DB_URI_CREDENTIALS'),
               (base+'?sslmode=disable','DB_URI_PARAMETERS')]
        for uri, reason in cases:
            with self.subTest(reason=reason), self.assertRaises(storage.ConnectionConfigError) as caught:
                storage.connection(uri)
            self.assertEqual(caught.exception.reason,reason)
            self.assertNotIn('synthetic',str(caught.exception))

    def test_fixed_pooler_password_special_chars(self):
        password = 'fake:@/?#% +ñ'
        uri = storage.configured_uri({'PESSE_DB_PASSWORD': password})
        config = storage.connection(uri)
        self.assertEqual(config['PGPASSWORD'], password)
        self.assertEqual(config['PGHOST'], 'aws-1-us-west-2.pooler.supabase.com')
        self.assertEqual(config['PGUSER'], 'postgres.' + storage.PROJECT)
        self.assertEqual(config['PGPORT'], '5432')
        self.assertEqual(config['PGSSLMODE'], 'require')

    def test_password_configuration_rejects_bad_values(self):
        for env, category in [
            ({}, 'DB_PASSWORD_MISSING'),
            ({'PESSE_DB_PASSWORD': 'postgresql://fake'}, 'DB_PASSWORD_FORMAT'),
            ({'PESSE_DB_PASSWORD': 'fake\npassword'}, 'DB_PASSWORD_FORMAT'),
            ({'PESSE_DB_PASSWORD': 'fake', 'PESSE_DB_URL': 'fake'}, 'DB_CONFIG_AMBIGUOUS'),
        ]:
            with self.subTest(category=category), self.assertRaises(storage.ConnectionConfigError) as caught:
                storage.configured_uri(env)
            self.assertEqual(caught.exception.reason, category)
            self.assertNotIn('fake', str(caught.exception))

    def test_query_error_categories(self):
        from unittest.mock import patch
        uri = storage.configured_uri({'PESSE_DB_PASSWORD': 'fake'})
        for message, category in [
            (b'FATAL: password authentication failed: fake', 'DB_AUTHENTICATION'),
            (b'FATAL: Tenant or user not found: fake', 'DB_POOLER_ACCOUNT'),
            (b'connection timed out: fake', 'DB_NETWORK'),
            (b'ERROR: permission denied: fake', 'DB_PERMISSION'),
            (b'unknown response fake', 'DB_QUERY_FAILED'),
        ]:
            error = subprocess.CalledProcessError(2, 'psql', stderr=message)
            with self.subTest(category=category), patch.object(storage.subprocess, 'check_output', side_effect=error):
                with self.assertRaises(storage.DatabaseQueryError) as caught:
                    storage.inventory(uri)
                self.assertEqual(str(caught.exception), category)
                self.assertNotIn('fake', str(caught.exception))

    def test_database_scope(self):
        host = f'db.{storage.PROJECT}.supabase.co'
        good = f'postgresql://postgres:synthetic@{host}:5432/postgres'
        self.assertEqual(storage.connection(good)['PGSSLMODE'], 'require')
        pool = f'postgresql://postgres.{storage.PROJECT}:synthetic@aws-0-us-west-2.pooler.supabase.com:5432/postgres'
        self.assertIn('default_transaction_read_only=on', storage.connection(pool)['PGOPTIONS'])
        for uri in [good+'?sslmode=disable',good.replace(host,'example.org'),pool.replace(storage.PROJECT,'other')]:
            with self.assertRaises(ValueError):
                storage.connection(uri)

if __name__ == '__main__':
    unittest.main()
