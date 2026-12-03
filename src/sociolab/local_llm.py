"""Shared local OpenAI-compatible chat transport. No cloud or fallback."""
from http.client import HTTPConnection
import json

from ._json import unique_object


def local_chat_completion(port,request,*,timeout):
    if type(port) is not int or not 1<=port<=65535:
        raise ValueError("explicit local server port required")
    body=json.dumps(request,ensure_ascii=False,sort_keys=True,separators=(",",":"),
        allow_nan=False).encode("utf-8")
    conn=HTTPConnection("127.0.0.1",port,timeout=timeout)
    try:
        conn.request("POST","/v1/chat/completions",body=body,
            headers={"Content-Type":"application/json"})
        response=conn.getresponse()
        if response.status!=200:
            raise RuntimeError("local chat provider HTTP "+str(response.status))
        data=response.read(1_048_577)
        if len(data)>1_048_576:
            raise RuntimeError("local chat response too large")
    finally:
        conn.close()
    value=json.loads(data,object_pairs_hook=unique_object)
    if value["model"]!=request["model"] or len(value["choices"])!=1:
        raise RuntimeError("unexpected local model response identity")
    return value["choices"][0],value.get("usage")
