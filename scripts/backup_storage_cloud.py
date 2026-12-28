"""Read-only cloud inventory and bounded downloads. No app dependencies."""
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import urllib.parse as url
import urllib.request as http

PROJECT = "sabfvfeletrinwloyryw"
ENDPOINT = f"https://{PROJECT}.supabase.co"
MAX_BYTES = 50_000_000
MAX_FILES = 5000
INVENTORY = """
select json_build_object(
  'buckets', (select json_agg(json_build_object('name', id, 'public', public)
                            order by id) from storage.buckets),
  'files', (select json_agg(json_build_object(
      'bucket', bucket_id, 'path', name, 'bytes', (metadata->>'size')::bigint,
      'version', version, 'etag', metadata->>'eTag', 'mime', metadata->>'mimetype',
      'updated_at', updated_at) order by bucket_id, name)
    from (select bucket_id,name,metadata,version,updated_at from storage.objects
          order by bucket_id,name limit 5001) as inventory)
);
"""

def child_env():
    return {key: os.environ[key] for key in ('PATH','HOME','LANG','TMPDIR','DOCKER_HOST')
            if key in os.environ}

class ConnectionConfigError(ValueError):
    """Fixed diagnostic identifier only; never hold the connection string."""
    def __init__(self, reason):
        self.reason = reason
        super().__init__(reason)

def configured_uri(env):
    """For the protected runner, assemble the fixed Pesse session pooler URI in memory.
    The legacy URI is accepted only when explicitly supplied by a local/test caller.
    """
    password = env.get('PESSE_DB_PASSWORD')
    legacy = env.get('PESSE_DB_URL')
    if password and legacy:
        raise ConnectionConfigError('DB_CONFIG_AMBIGUOUS')
    if password:
        if (not password.strip() or any(c in password for c in '\r\n\x00')
                or password.startswith(('postgresql://', 'postgres://'))
                or password in ('[YOUR-PASSWORD]', 'YOUR-PASSWORD', '[YOUR_PASSWORD]')):
            raise ConnectionConfigError('DB_PASSWORD_FORMAT')
        uri = ('postgresql://postgres.' + PROJECT + ':' + url.quote(password, safe='')
               + '@aws-1-us-west-2.pooler.supabase.com:5432/postgres?sslmode=require')
        connection(uri)
        return uri
    if legacy:
        return legacy
    raise ConnectionConfigError('DB_PASSWORD_MISSING')

class DatabaseQueryError(RuntimeError):
    """Only a fixed category, never a raw subprocess message."""
    pass

def query_failure(stderr):
    message = (stderr or b'').decode('utf-8', errors='replace').lower()
    if any(s in message for s in ('password authentication failed', 'invalid password', 'authentication failed')):
        return 'DB_AUTHENTICATION'
    if any(s in message for s in ('tenant or user not found', 'role does not exist')):
        return 'DB_POOLER_ACCOUNT'
    if any(s in message for s in ('timeout expired', 'connection timed out', 'could not connect to server', 'could not translate host name', 'network is unreachable')):
        return 'DB_NETWORK'
    if 'permission denied' in message:
        return 'DB_PERMISSION'
    return 'DB_QUERY_FAILED'

def connection(uri):
    try:
        parsed = url.urlsplit(uri)
        host = parsed.hostname or ''
        user = url.unquote(parsed.username or '')
        port = parsed.port
    except (TypeError, ValueError):
        raise ConnectionConfigError('DB_URI_PARSE') from None
    if parsed.scheme not in ('postgres', 'postgresql'):
        raise ConnectionConfigError('DB_URI_SCHEME')
    direct = host == f'db.{PROJECT}.supabase.co'
    pool_host = bool(re.fullmatch(r'[a-z0-9-]+\.pooler\.supabase\.com', host))
    if not (direct or pool_host):
        raise ConnectionConfigError('DB_URI_HOST')
    if pool_host and not user.endswith('.' + PROJECT):
        raise ConnectionConfigError('DB_URI_POOLER_USER')
    if port not in (None, 5432):
        raise ConnectionConfigError('DB_URI_PORT')
    if parsed.path != '/postgres':
        raise ConnectionConfigError('DB_URI_DATABASE')
    if not parsed.password or not user:
        raise ConnectionConfigError('DB_URI_CREDENTIALS')
    if parsed.fragment or parsed.query not in ('', 'sslmode=require', 'sslmode=verify-full'):
        raise ConnectionConfigError('DB_URI_PARAMETERS')
    return dict(child_env(), PGHOST=host, PGPORT='5432', PGUSER=user,
                PGPASSWORD=url.unquote(parsed.password), PGDATABASE='postgres',
                PGSSLMODE='verify-full' if parsed.query.endswith('verify-full') else 'require',
                PGCONNECT_TIMEOUT='15', PGOPTIONS='-c default_transaction_read_only=on -c statement_timeout=30000')

def inventory(uri):
    try:
        raw = subprocess.check_output(
            ['psql', '-X', '-w', '-A', '-t', '-v', 'ON_ERROR_STOP=1', '-c', INVENTORY],
            env=connection(uri), stderr=subprocess.PIPE, timeout=60)
    except subprocess.CalledProcessError as exc:
        raise DatabaseQueryError(query_failure(exc.stderr)) from None
    except subprocess.TimeoutExpired:
        raise DatabaseQueryError('DB_NETWORK') from None
    return validate(json.loads(raw))

def valid(part):
    return (isinstance(part, str) and part not in ('', '.', '..')
            and not re.search(r'[/\\\x00-\x1f]|^[a-zA-Z]:', part))

def validate(plan):
    buckets, files = plan['buckets'], plan['files']
    if not buckets or not files or len(files) > MAX_FILES:
        raise ValueError('Unexpected inventory count')
    names = set()
    for bucket in buckets:
        name = bucket['name']
        if not valid(name) or name in names or type(bucket['public']) is not bool:
            raise ValueError('Invalid bucket')
        names.add(name)
    seen = set()
    total = 0
    for item in files:
        key = (item['bucket'], item['path'])
        if (key[0] not in names or not all(map(valid, key[1].split('/')))
                or key in seen or type(item['bytes']) is not int or item['bytes'] < 0
                or not item.get('version')):
            raise ValueError('Invalid object metadata')
        seen.add(key)
        total += item['bytes']
    if total > MAX_BYTES:
        raise ValueError('Storage budget exceeded before download')
    return plan

class NoRedirect(http.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None

def download(request):
    return http.build_opener(NoRedirect()).open(request, timeout=60)

def copy_storage(work, plan, key, fetch=download):
    validate(plan)
    files = []
    for item in plan['files']:
        parts = [item['bucket'], *item['path'].split('/')]
        obj = '/'.join(url.quote(part, safe='') for part in parts)
        req = http.Request(ENDPOINT + '/storage/v1/object/authenticated/' + obj,
                           headers={'apikey': key, 'Accept-Encoding': 'identity'})
        dest = Path(work, 'storage', *parts)
        dest.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        sha = hashlib.sha256()
        remaining = item['bytes']
        with fetch(req) as response, dest.open('xb') as stream:
            length = response.headers.get('Content-Length')
            if (response.status != 200 or length is not None and int(length) != remaining
                    or response.headers.get('Content-Encoding', 'identity') != 'identity'):
                raise ValueError('Invalid Storage response')
            while remaining:
                chunk = response.read(min(remaining, 65536))
                if not chunk:
                    raise ValueError('Incomplete Storage download')
                sha.update(chunk)
                stream.write(chunk)
                remaining -= len(chunk)
            if response.read(1):
                raise ValueError('Unexpected extra bytes')
        files.append(dict(item, sha256=sha.hexdigest()))
    manifest = dict(plan, files=files, created_at=dt.datetime.now(dt.timezone.utc).isoformat())
    with Path(work, 'storage-manifest.json').open('x', encoding='utf-8') as out:
        json.dump(manifest, out, ensure_ascii=False)

def check_snapshot(before, after):
    if before != after:
        raise RuntimeError('Storage changed during export')
