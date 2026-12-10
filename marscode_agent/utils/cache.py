import sqlite3
import hashlib
import json
import threading
from typing import Optional

class HashKey:
    def __init__(self, info):
        self.cache_key = json.dumps(info, sort_keys=True)
        self.cache_hash = int(hashlib.sha256(self.cache_key.encode()).hexdigest()[:8], 16)

class Cache:
    def __init__(self, fn):
        self.lock = threading.Lock()
        self.cache_db = sqlite3.connect(fn, check_same_thread=False)

        if not self.cache_db.execute('select * from sqlite_master where type="table" and name="cache"').fetchone():
            print('! creating cache', fn)
            self.cache_db.executescript('create table cache(input_hash int primary key on conflict replace, input text, output text)')
            self.cache_db.executescript('create index cache_input_hash_index on cache(input_hash)')

    def get(self, k: HashKey) -> Optional[object]:
        with self.lock:
            c = self.cache_db.cursor()
            c.execute('select input, output from cache where input_hash=?', (k.cache_hash,))
            r = c.fetchone()
        if r is None:
            #print('cache: failed to get', k.cache_hash)
            return None
        cache_in, cache_out = r
        if cache_in!=k.cache_key:
            print('cache: key collision', k.cache_hash)
            return None
        return json.loads(cache_out)

    def put(self, k: HashKey, v: object):
        with self.lock:
            c = self.cache_db.cursor()
            c.execute('insert or replace into cache(input_hash, input, output) values (?, ?, ?)', (k.cache_hash, k.cache_key, json.dumps(v)))
            self.cache_db.commit()


class NullCache:
    def __init__(self):
        pass

    def get(self, k: HashKey) -> Optional[object]:
        return None

    def put(self, k: HashKey, v: object):
        pass