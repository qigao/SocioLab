"""Acquire and inspect version-pinned public Dataverse *metadata only*.

The documented native API and DDI format bind the file identity and variable
inventory. Neither supplied documents nor metadata checks authenticate the
actual tabular bytes, consent, roster, column meanings or historical stages.
"""
from hashlib import sha256
import json
from pathlib import Path
import re
from urllib.parse import urlencode
from urllib.request import Request, build_opener, HTTPRedirectHandler
from xml.etree import ElementTree as ET

from ._json import unique_object
from .semantic_llm import _digest

DOI="10.7910/DVN/EOYZKH"
VERSION="7.1"
ROUND_FILE="all_studies_round_data.tab"
MAX_EVIDENCE_BYTES=4*1024*1024
MAX_COLUMNS=128
MAX_ROWS=100_000
BASE="https://dataverse.harvard.edu"
VERSION_URL=BASE+"/api/datasets/:persistentId/versions/"+VERSION+"?"+urlencode(
    {"persistentId":"doi:"+DOI,"excludeFiles":"false"})
_UNF=re.compile(r"UNF:[0-9]+:[A-Za-z0-9+/]+={0,2}\Z")


def _api_file(raw):
    value=json.loads(raw.decode("utf-8"),object_pairs_hook=unique_object)
    if type(value) is not dict or value.get("status")!="OK" or type(value.get("data")) is not dict:
        raise ValueError("invalid Dataverse version metadata response")
    version=value["data"]
    if (version.get("datasetPersistentId")!="doi:"+DOI or
            type(version.get("versionNumber")) is not int or version["versionNumber"]!=7 or
            type(version.get("versionMinorNumber")) is not int or version["versionMinorNumber"]!=1 or
            version.get("versionState")!="RELEASED"):
        raise ValueError("Dataverse metadata must identify the exact released candidate version")
    files=version.get("files")
    if type(files) is not list:
        raise ValueError("Dataverse version metadata must include its file list")
    selected=[entry for entry in files if type(entry) is dict and entry.get("label")==ROUND_FILE]
    if len(selected)!=1:
        raise ValueError("Dataverse version must identify exactly one corrected round file")
    entry=selected[0]
    file=entry.get("dataFile")
    if (type(file) is not dict or entry.get("restricted") is not False or
            file.get("filename")!=ROUND_FILE or file.get("tabularData") is not True or
            type(file.get("id")) is not int or not 1<=file["id"]<10**20 or
            type(file.get("UNF")) is not str or not _UNF.fullmatch(file["UNF"])):
        raise ValueError("Dataverse round-file identity, public tabular status or UNF missing")
    return str(file["id"]),file["UNF"]


def _ddi(raw,file_id,unf):
    # DDI is parsed as data, not a document with executable external entities.
    # Reject DTD/entity declarations and parse only bounded UTF-8 XML.
    text=raw.decode("utf-8-sig")
    if re.search(r"<!\s*(?:DOCTYPE|ENTITY)\b",text,re.IGNORECASE):
        raise ValueError("DDI must not contain DTD or entity declarations")
    try:
        root=ET.fromstring(text)
    except ET.ParseError as error:
        raise ValueError("invalid Dataverse DDI XML") from error
    # The official examples use unqualified names; namespaced DDI exports
    # carry the same local element names.
    for node in root.iter():
        node.tag=node.tag.rsplit("}",1)[-1]
    files=root.findall("fileDscr")
    data=root.findall("dataDscr")
    if root.tag!="codeBook" or len(files)!=1 or len(data)!=1 or files[0].get("ID")!="f"+file_id:
        raise ValueError("DDI must describe the selected Dataverse file")
    file=files[0]
    notes=[node.text for node in file.findall("notes") if node.get("type")=="VDC:UNF"]
    if notes!=[unf]:
        raise ValueError("DDI file UNF does not match version metadata")
    counts=[]
    for name,limit in (("varQnty",MAX_COLUMNS),("caseQnty",MAX_ROWS)):
        items=file.findall("fileTxt/dimensns/"+name)
        if len(items)!=1 or not re.fullmatch(r"[1-9][0-9]{0,5}",items[0].text or ""):
            raise ValueError("invalid DDI dimension")
        count=int(items[0].text)
        if count>limit:
            raise ValueError("DDI dimension exceeds audit budget")
        counts.append(count)
    variables=data[0].findall("var")
    names=[]
    for variable in variables:
        name=variable.get("name")
        if type(name) is not str or not name.strip() or len(name)>128:
            raise ValueError("invalid DDI variable name")
        locations=variable.findall("location")
        if len(locations)!=1 or locations[0].get("fileid")!="f"+file_id:
            raise ValueError("DDI variable does not belong to selected file")
        names.append(name)
    if len(names)!=counts[0] or len(set(names))!=len(names):
        raise ValueError("DDI variable inventory does not match its dimensions")
    return {"variables":counts[0],"observations":counts[1]},set(names)


def inspect_metadata(metadata,codebook,*,expected_file_id=None):
    """Check local version JSON and DDI correspondence, not authenticity."""
    file_id,unf=_api_file(metadata)
    if expected_file_id is not None and file_id!=expected_file_id:
        raise ValueError("review file ID does not match Dataverse version metadata")
    shape,names=_ddi(codebook,file_id,unf)
    evidence={"file_id":file_id,"file_unf":unf,"ddi_shape":shape,
        "catalogue_shape_matches":shape=={"variables":34,"observations":28460},
        "version_and_ddi_correspondence_checked":True,
        "source_bytes_unf_verified":False,"external_authenticity_attested":False,
        "version_specific_variable_labels_attested":False}
    return evidence,names


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        raise ValueError("metadata request redirected; retrieve official evidence explicitly")


def _fetch(url,accept):
    with build_opener(_NoRedirect()).open(Request(url,headers={"Accept":accept}),timeout=30) as response:
        raw=response.read(MAX_EVIDENCE_BYTES+1)
    if not raw or len(raw)>MAX_EVIDENCE_BYTES:
        raise ValueError("public metadata response empty or exceeds byte budget")
    return raw


def fetch_adaptive_task_metadata(directory):
    """Fetch two public metadata documents into a fresh local directory.

    No raw records, login, token, archive download or automatic source mapping.
    The DDI endpoint uses the selected numeric file ID; matching its file UNF
    is not a claim that version-specific variable labels are authenticated.
    """
    root=Path(directory)
    if root.exists():
        raise ValueError("metadata destination must be a fresh directory")
    metadata=_fetch(VERSION_URL,"application/json")
    file_id,_=_api_file(metadata)
    ddi_url=BASE+"/api/access/datafile/"+file_id+"/metadata/ddi"
    codebook=_fetch(ddi_url,"application/xml")
    evidence,_=inspect_metadata(metadata,codebook,expected_file_id=file_id)
    if not evidence["catalogue_shape_matches"]:
        raise ValueError("retrieved DDI shape differs from reviewed corrected catalogue")
    root.mkdir(mode=0o700)
    files={}
    for name,raw in (("metadata.json",metadata),("codebook.xml",codebook)):
        with (root/name).open("xb") as stream:
            stream.write(raw)
        files[name]={"sha256":"sha256:"+sha256(raw).hexdigest(),"bytes":len(raw)}
    report={"schema":"sociolab.adaptive-task-metadata-acquisition.v1",
        "doi":DOI,"version":VERSION,"metadata_url":VERSION_URL,"ddi_url":ddi_url,
        "metadata":evidence,"file_fingerprints":files,"raw_records_downloaded":False,
        "authorization_verified":False,"status":"NOT_ADMITTED","empirical_admitted":False}
    report["result_hash"]=_digest(report)
    return report
