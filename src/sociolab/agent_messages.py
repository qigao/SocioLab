"""Private content-addressed body snapshots for a single society invocation.

The durable run store is authoritative; this disposable file is not a
second history authority and is never opened by public observers.
"""
from collections.abc import Mapping
from contextlib import closing, contextmanager
from hashlib import sha256
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory


@contextmanager
def open_body_archive():
    with TemporaryDirectory(prefix="sociolab-bodies-") as directory:
        with closing(sqlite3.connect(str(Path(directory)/"bodies.sqlite3"))) as db:
            db.execute("PRAGMA cache_size=-2048")
            db.execute("""CREATE TABLE bodies (
                seq INTEGER PRIMARY KEY,
                digest TEXT NOT NULL UNIQUE,
                body TEXT NOT NULL
            )""")
            yield BodyArchive(db,0)


class BodyArchive(Mapping):
    """Read-only cutoff view of a private linear append-only body file."""
    def __init__(self,db,count):
        self._db=db
        self._count=count

    def __len__(self):
        return self._count

    def __iter__(self):
        for key, in self._db.execute("SELECT digest FROM bodies WHERE seq<=? ORDER BY seq",(self._count,)):
            yield key

    def __getitem__(self,key):
        row=self._db.execute("SELECT body FROM bodies WHERE digest=? AND seq<=?",
            (key,self._count)).fetchone()
        if row is None:
            raise KeyError(key)
        return row[0]

    def extends(self,other):
        return isinstance(other,BodyArchive) and self._db is other._db and self._count>=other._count

    def extend(self,new_bodies):
        """Append only new distinct bytes; earlier views remain unchanged."""
        if self._db.execute("SELECT COALESCE(MAX(seq),0) FROM bodies").fetchone()[0]!=self._count:
            raise ValueError("body archive append requires its current linear head")
        count=self._count
        with self._db:
            for key,body in new_bodies.items():
                if type(body) is not str or key!="sha256:"+sha256(body.encode("utf-8")).hexdigest():
                    raise ValueError("committed message body differs from exact content binding")
                if key in self:
                    continue
                count+=1
                self._db.execute("INSERT INTO bodies VALUES(?,?,?)",(count,key,body))
        return self if count==self._count else BodyArchive(self._db,count)

    def after(self,count):
        if not 0<=count<=self._count:
            raise ValueError("body cutoff must identify an admitted prefix")
        return dict(self._db.execute("SELECT digest,body FROM bodies WHERE seq>? AND seq<=? ORDER BY seq",
            (count,self._count)))


def merge_bodies(bodies,new_bodies):
    # Direct explicit policy experiments still consume and return owned
    # dictionaries. The live LLM runner uses an immutable disk cutoff.
    return bodies.extend(new_bodies) if isinstance(bodies,BodyArchive) else {**bodies,**new_bodies}
