"""Disposable derived governance archive, addressed by immutable replay versions.

The event journal remains authoritative. A replay fork shares the private
archive file but owns its own version; only ancestors of that version
can be queried. Closed motions retain their full vote and settlement evidence.
"""
from contextlib import contextmanager
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from threading import RLock
from weakref import finalize


def _close(db,directory):
    try:
        db.close()
    finally:
        directory.cleanup()


class GovernanceArchive:
    def __init__(self):
        directory=TemporaryDirectory(prefix="sociolab-governance-")
        self.path=Path(directory.name)/"history.sqlite3"
        self.db=sqlite3.connect(str(self.path),check_same_thread=False)
        self._lock=RLock()
        self._cleanup=finalize(self,_close,self.db,directory)
        self.db.execute("PRAGMA cache_size=-2048")
        self.db.execute("PRAGMA temp_store=FILE")
        self.db.executescript("""
            CREATE TABLE versions (
                version INTEGER PRIMARY KEY,
                parent INTEGER REFERENCES versions(version)
            );
            CREATE TABLE history (
                id INTEGER PRIMARY KEY,
                version INTEGER NOT NULL REFERENCES versions(version),
                group_id TEXT NOT NULL,
                field TEXT NOT NULL,
                at INTEGER NOT NULL,
                item TEXT NOT NULL
            );
            CREATE INDEX history_scope ON history(group_id,field,version,at,id);
        """)

    @contextmanager
    def transaction(self):
        with self._lock,self.db:
            yield

    def append(self,parent,entries):
        """Stage a new immutable version in the caller's transaction."""
        if not entries:
            return parent
        version=self.db.execute("INSERT INTO versions(parent) VALUES(?)",(parent,)).lastrowid
        self.db.executemany("INSERT INTO history(version,group_id,field,at,item) VALUES(?,?,?,?,?)",
            ((version,group,field,at,json.dumps(item,ensure_ascii=False,allow_nan=False,
                separators=(",",":"))) for group,field,at,item in entries))
        return version

    def transfer_totals(self,version):
        """Aggregate immutable settled transfers, not whole historical motions."""
        sql="""WITH RECURSIVE ancestry(version) AS (
            SELECT ? UNION ALL
            SELECT v.parent FROM versions v JOIN ancestry a ON v.version=a.version
            WHERE v.parent IS NOT NULL
        )
        SELECT h.group_id,json_extract(h.item,'$.terms.counterparty'),
            SUM(json_extract(h.item,'$.resource_transferred'))
        FROM history h JOIN ancestry a ON h.version=a.version
        WHERE h.field='motions' AND json_extract(h.item,'$.kind')='agreement_offer'
            AND json_extract(h.item,'$.resource_transferred')>0
        GROUP BY h.group_id,json_extract(h.item,'$.terms.counterparty')
        ORDER BY h.group_id,json_extract(h.item,'$.terms.counterparty')"""
        with self._lock:
            return self.db.execute(sql,(version,)).fetchall()

    def recent_joint_executions(self,version):
        # Global chronological order matches joint_activities.network.
        # Eight archived executions suffice when merged with live offers.
        sql="""WITH RECURSIVE ancestry(version) AS (
            SELECT ? UNION ALL
            SELECT v.parent FROM versions v JOIN ancestry a ON v.version=a.version
            WHERE v.parent IS NOT NULL
        )
        SELECT h.group_id,h.item FROM history h JOIN ancestry a ON h.version=a.version
        WHERE h.field='motions' AND json_extract(h.item,'$.kind')='joint_activity_offer'
            AND json_extract(h.item,'$.status')='executed'
        ORDER BY h.at DESC,json_extract(h.item,'$.motion_record_id') DESC LIMIT 8"""
        with self._lock:
            return [(key,json.loads(item)) for key,item in self.db.execute(sql,(version,))]

    def items(self,version,group,field,limit=None):
        if version is None:
            return []
        # The lineage is a DAG of immutable versions, not a mutable global
        # history. An abandoned or sibling version is not an ancestor.
        sql="""WITH RECURSIVE ancestry(version) AS (
            SELECT ? UNION ALL
            SELECT v.parent FROM versions v JOIN ancestry a ON v.version=a.version
            WHERE v.parent IS NOT NULL
        )
        SELECT h.item FROM history h JOIN ancestry a ON h.version=a.version
        WHERE h.group_id=? AND h.field=? ORDER BY h.at DESC,h.id DESC"""
        args=(version,group,field)
        if limit is not None:
            sql+=" LIMIT ?"
            args+=(limit,)
        with self._lock:
            result=[json.loads(item) for item, in self.db.execute(sql,args)]
        result.reverse()
        return result
