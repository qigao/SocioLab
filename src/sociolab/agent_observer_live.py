"""Read-only loopback delivery of committed society observation frames.

The producer owns the incremental SQLite journal. Standalone exported JSON
journals can also be observed. The server reads only committed event rows,
never private evidence or bodies, and never runs an agent policy.
"""
from hashlib import sha256
from http.server import BaseHTTPRequestHandler,HTTPServer
import json
import sqlite3
from pathlib import Path
from urllib.parse import parse_qs,urlsplit

from ._json import unique_object
from .events import EventDataset
from .agent_store import read_journal
from .agent_observer import SocietyObserver,FRAME_PAGE_SIZE
from .agent_experiments import _case
from .agent_observer_html import render_society_html

MAX_JOURNAL_BYTES=64*1024*1024
UPDATE_SCHEMA="sociolab.agent-society-update.v11"


class _JournalObserver:
    def __init__(self,path):
        self.path=Path(path)
        self.observer=SocietyObserver()
        self.fingerprint=None
        self.dataset=None

    def refresh(self):
        if self.path.suffix==".sqlite3":
            dataset=read_journal(self.path,self.dataset)
            if dataset is not self.dataset:
                self.observer.refresh(dataset)
                self.dataset=dataset
            return self.observer
        with self.path.open("rb") as stream:
            raw=stream.read(MAX_JOURNAL_BYTES+1)
        if len(raw)>MAX_JOURNAL_BYTES:
            raise ValueError("society journal exceeds the live observation byte budget")
        digest=sha256(raw).hexdigest()
        if digest!=self.fingerprint:
            dataset=EventDataset.from_mapping(json.loads(raw.decode("utf-8"),object_pairs_hook=unique_object))
            self.observer.refresh(dataset)
            self.fingerprint=digest
        return self.observer


class _SocietyHTTPServer(HTTPServer):
    allow_reuse_address=False

    def __init__(self,path,port):
        if type(port) is not int or not 0<=port<=65535:
            raise ValueError("port must be an integer in [0,65535]")
        self.source=_JournalObserver(path)
        self.source.refresh()
        super().__init__(("127.0.0.1",port),_Handler)
        self.authority=f"127.0.0.1:{self.server_port}"


class _Handler(BaseHTTPRequestHandler):
    def log_message(self,format,*args):
        pass

    def _send(self,status,body,content_type):
        self.send_response(status)
        self.send_header("Content-Type",content_type)
        self.send_header("Content-Length",str(len(body)))
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Referrer-Policy","no-referrer")
        self.send_header("X-Frame-Options","DENY")
        self.end_headers()
        self.wfile.write(body)

    def _json(self,status,value):
        self._send(status,json.dumps(value,ensure_ascii=False,allow_nan=False,
            separators=(",",":")).encode("utf-8"),"application/json; charset=utf-8")

    def do_GET(self):
        # No CORS and no external bind. Reject DNS rebinding aliases.
        if self.headers.get("Host")!=self.server.authority:
            self._json(403,{"error":"loopback authority required"})
            return
        if self.headers.get("Sec-Fetch-Site") not in (None,"none","same-origin"):
            self._json(403,{"error":"same-origin access required"})
            return
        target=urlsplit(self.path)
        if target.path not in ("/","/updates","/case") or target.netloc or target.scheme:
            self._json(404,{"error":"unknown observation endpoint"})
            return
        try:
            if target.path=="/":
                if target.query:
                    raise ValueError("root endpoint accepts no query")
                after=None
            elif target.path=="/case":
                params=parse_qs(target.query,strict_parsing=True)
                if set(params)!={"tick","kind","index","anchor"} or any(len(v)!=1 for v in params.values()):
                    raise ValueError("case requires tick, kind, index and journal anchor")
                tick,kind,index,anchor=(params[k][0] for k in ("tick","kind","index","anchor"))
                if any(not v.isascii() or not v.isdecimal() or len(v)>4 for v in (tick,index)):
                    raise ValueError("invalid case tick or index")
            else:
                params=parse_qs(target.query,strict_parsing=True)
                if set(params)!={"after","anchor"} or any(len(v)!=1 for v in params.values()):
                    raise ValueError("updates require one frame count and journal anchor")
                count=params["after"][0]
                if not count.isascii() or not count.isdecimal() or len(count)>3:
                    raise ValueError("invalid frame count")
                after=int(count)
                if after<1:
                    raise ValueError("updates require at least the initial frame")
                anchor=params["anchor"][0]
        except ValueError as error:
            self._json(400,{"error":str(error)})
            return
        try:
            observer=self.server.source.refresh()
        except (OSError,ValueError,KeyError,TypeError,sqlite3.Error) as error:
            # Never publish an invalid partial tail or silently serve stale data.
            self._json(409,{"error":f"journal admission failed: {type(error).__name__}"})
            return
        if target.path=="/case":
            try:
                result=_case(observer,int(tick),kind,int(index),anchor)
            except ValueError as error:
                self._json(409,{"error":str(error)})
                return
            self._json(200,result)
            return
        if after is None:
            # Bootstrap with only one page. The browser consumes subsequent
            # pages through the same anchored updates endpoint.
            report=observer.report(min(observer.frame_count,FRAME_PAGE_SIZE))
            self._send(200,render_society_html(report,live=True).encode("utf-8"),
                "text/html; charset=utf-8")
            return
        if after>observer.frame_count or observer.head(after)["journal_hash"]!=anchor:
            self._json(409,{"error":"observation anchor does not identify the retained prefix"})
            return
        frames=observer.page(after,FRAME_PAGE_SIZE)
        head=observer.head(after+len(frames))
        self._json(200,{"schema":UPDATE_SCHEMA,"after":after,"anchor":anchor,
            "journal_hash":head["journal_hash"],"report_hash":head["report_hash"],
            "frames":frames})


def serve_society(dataset_path,*,port=8765):
    """Serve an initialized local journal until interrupted."""
    with _SocietyHTTPServer(dataset_path,port) as server:
        print(f"Society Observer: http://{server.authority}/",flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            return
