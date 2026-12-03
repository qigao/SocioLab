"""Opt-in authenticated local restart checkpoints for the synthetic stream.

A private external key authenticates the cache, not the original observations.
The authoritative numbered receipts are never replaced or pruned.
"""
from hashlib import sha256
import hmac
from importlib.metadata import version
import json
import os
from pathlib import Path
import stat
import sys
from uuid import uuid4

from . import observation_protocol as op
from . import observation_store as store
from . import observation_journal_bridge as bridge
from .tracking_store import _fsync_directory
from ._json import unique_object

SCHEMA="sociolab.observation-stream-cache.v6"


def _canonical(value):
    return json.dumps(value,ensure_ascii=False,sort_keys=True,
        separators=(",",":"),allow_nan=False).encode("utf-8")


def _private_bytes(path,limit):
    descriptor=os.open(path,os.O_RDONLY | getattr(os,"O_NOFOLLOW",0) | getattr(os,"O_NONBLOCK",0))
    with os.fdopen(descriptor,"rb") as stream:
        info=os.fstat(stream.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_uid!=os.geteuid() or
                stat.S_IMODE(info.st_mode)&0o077):
            raise ValueError("checkpoint inputs must be private owner-controlled regular files")
        if info.st_size>limit:
            raise ValueError("checkpoint input exceeds byte budget")
        data=stream.read(limit+1)
        if len(data)>limit:
            raise ValueError("checkpoint input exceeds byte budget")
        return data


def _file_hash(path):
    return sha256(_private_bytes(path,op.MAX_JSON_BYTES)).hexdigest()


def _runtime():
    # A changed implementation/runtime must not silently bless old derived
    # state. Include the source closure rather than just the package version.
    root=Path(__file__).resolve().parent
    modules=[(str(p.relative_to(root)),sha256(p.read_bytes()).hexdigest())
             for p in sorted(root.rglob("*.py"))]
    return sha256(_canonical({"python":sys.version,"platform":sys.platform,
        "packages":{name:version(name) for name in ("networkx","numpy","pandas")},
        "modules":modules})).hexdigest()


def _encode_state(state):
    return {**state,**{field:[[list(key),value] for key,value in state[field].items()]
        for field in ("active","heads","counts")},
        "source_revisions":[list(key) for key in sorted(state["source_revisions"])]}


def _decode_state(value):
    return {**value,**{field:{tuple(key):item for key,item in value[field]}
        for field in ("active","heads","counts")},
        "source_revisions":{tuple(key) for key in value["source_revisions"]}}


def _write_checkpoint(root,filename,envelope,*,byte_limit=op.MAX_JSON_BYTES):
    raw=_canonical(envelope)+b"\n"
    if len(raw)>byte_limit:
        raise ValueError("authenticated checkpoint exceeds byte budget")
    pending=root/f".pending-{uuid4().hex}.json"
    try:
        descriptor=os.open(pending,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        with os.fdopen(descriptor,"wb") as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(pending,root/filename)
        _fsync_directory(root)
    finally:
        try:
            pending.unlink(missing_ok=True)
        except OSError:
            pass


class _Recovery:
    def __init__(self,projection,key_path,every):
        if type(every) is not int or not 1<=every<bridge.MAX_CHECKPOINTS:
            raise ValueError("checkpoint interval must be between 1 and 64")
        self.projection=projection
        self.key_path=Path(key_path).absolute()
        self.every=every
        self.manifest=[]
        self.saved=-1

    def _mac(self,payload):
        return hmac.new(self.key,_canonical(payload),sha256).hexdigest()

    def load(self,root):
        if self.key_path.resolve().is_relative_to(root.resolve()):
            raise ValueError("checkpoint key must be outside the observation store")
        self.key=_private_bytes(self.key_path,32)
        if len(self.key)!=32:
            raise ValueError("checkpoint key must contain exactly 32 random bytes")
        self.runtime=_runtime()
        self.root=str(root.resolve())
        paths=store._paths(root)
        for i,path in enumerate(paths):
            if path.name!=f"{i:08d}.json":
                raise ValueError("observation checkpoint sequence has a gap")
        if len(paths)>bridge.MAX_CHECKPOINTS:
            raise ValueError("journal bridge checkpoint budget exceeded")
        cache_path=root/store.STREAM_CACHE
        if cache_path.exists():
            def invalid(_):
                raise ValueError("nonfinite checkpoint JSON number")
            envelope=json.loads(_private_bytes(cache_path,op.MAX_JSON_BYTES).decode("utf-8"),
                object_pairs_hook=unique_object,parse_constant=invalid)
            op._fields(envelope,"schema payload mac","authenticated stream checkpoint")
            if (envelope["schema"]!=SCHEMA or type(envelope["mac"]) is not str or
                    len(envelope["mac"])!=64 or any(c not in "0123456789abcdef" for c in envelope["mac"])):
                raise ValueError("unsupported authenticated stream checkpoint")
            payload=envelope["payload"]
            if not hmac.compare_digest(envelope["mac"],self._mac(payload)):
                raise ValueError("authenticated stream checkpoint MAC mismatch")
            op._fields(payload,"root runtime manifest state network behavior rows",
                "authenticated checkpoint payload")
            if payload["root"]!=self.root or payload["runtime"]!=self.runtime:
                raise ValueError("authenticated stream checkpoint store or runtime mismatch")
            manifest=payload["manifest"]
            if type(manifest) is not list or not 1<=len(manifest)<=len(paths):
                raise ValueError("authenticated stream checkpoint prefix missing")
            for path,expected in zip(paths,manifest):
                if _file_hash(path)!=expected:
                    raise ValueError("authenticated stream checkpoint prefix file differs")
            self.manifest=manifest[:]
            self.saved=len(manifest)-1
            state=_decode_state(payload["state"])
            if state["head"]!=store._read_checkpoint(paths[self.saved],self.saved):
                raise ValueError("authenticated stream checkpoint anchor differs")
            self.projection.restore(state,payload["network"],payload["behavior"],payload["rows"])
            # Warm only the current endpoint cache; no historical projection
            # visits or structure analysis are performed.
            if store._report(state,state["head"]["timeline"]["as_of"],
                    cache=self.projection.cache)!=state["head"]["timeline"]:
                raise ValueError("authenticated stream checkpoint timeline differs")
            start=self.saved+1
            state,_=store._replay_paths(paths,state=state,start=start,
                visitor=self.projection.visit,cache=self.projection.cache)
            mode="AUTHENTICATED_TAIL_REPLAY"
        else:
            start=0
            state,_=store._replay_paths(paths,visitor=self.projection.visit,
                cache=self.projection.cache)
            mode="FULL_REPLAY"
        self.projection.recovery={"mode":mode,"checkpoint_sequence":start-1 if start else None,
            "prefix_files_verified":start,"receipt_checkpoints_replayed":len(paths)-start,
            "cache_authenticated":bool(start),"external_timestamp_authenticated":False}
        # Establish a durable starting checkpoint before reading new input.
        self.finish(root,state)
        return state

    def _save(self,root,state):
        seq=state["head"]["sequence"]
        if seq==self.saved:
            return
        for i in range(len(self.manifest),seq+1):
            self.manifest.append(_file_hash(root/f"{i:08d}.json"))
        if len(self.manifest)!=seq+1 or len(self.projection.rows)!=seq+1:
            raise RuntimeError("authenticated checkpoint sequence differs from projection")
        payload={"root":self.root,"runtime":self.runtime,"manifest":self.manifest,
            "state":_encode_state(state),"network":self.projection.checkpoint_state(),
            "behavior":self.projection.behavior.to_dict(),"rows":self.projection.rows}
        _write_checkpoint(root,store.STREAM_CACHE,{"schema":SCHEMA,"payload":payload,"mac":self._mac(payload)})
        self.saved=seq

    def finish(self,root,state):
        try:
            self._save(root,state)
        except (OSError,ValueError) as error:
            raise OSError("authoritative receipt may already be committed; checkpoint save failed; "
                "inspect and retry the identical request") from error

    def committed(self,root,state):
        if state["head"]["sequence"]-self.saved>=self.every:
            self.finish(root,state)
