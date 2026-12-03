"""Explicit synthetic protocol succession over separate authenticated sources.

A renewal chain orders independently registered protocols. It does not
identify actors across them, pool metrics, copy model state or admit historical
targets. All predecessor gates are rechecked before advancing the current tip.
"""
from contextlib import contextmanager,ExitStack
from copy import deepcopy
from pathlib import Path

from . import observation_protocol as op
from . import observation_store as receipts
from .observation_checkpoint import _file_hash
from .tracking_store import _locked_store
from . import observation_journal_bridge as bridge
from . import network_horizon_forecast as nf
from . import network_window_supervisor as windows
from . import network_lifecycle_checkpoint as cp
from .observation_alignment import _LiveObservationReader
from .semantic_llm import _digest

PLAN="sociolab.network-protocol-renewal-plan.v1"
REPORT="sociolab.network-protocol-renewal-report.v4"
MAX_GENERATIONS=16


def freeze_network_protocol_renewal(predecessor,successor,*,authorization_ref):
    """Register a prospective, nonoverlapping protocol boundary."""
    old,_=op._replay(predecessor)
    new,_=op._replay(successor)
    for protocol in (old,new):
        if protocol["origin"]!="synthetic":
            raise ValueError("network protocol renewal is synthetic research only")
        bridge._limits(protocol)
    if predecessor["protocol_hash"]==successor["protocol_hash"]:
        raise ValueError("renewal requires a distinct successor protocol")
    old_end=old["waves"][-1]["receipt_deadline"]
    new_start=new["waves"][0]["observed_at"]
    if op._time(new_start)<=op._time(old_end):
        raise ValueError("successor observation must follow the predecessor final receipt deadline")
    op._id(authorization_ref,"protocol renewal authorization reference")
    if not authorization_ref.startswith("synthetic-live-"):
        raise ValueError("explicit synthetic-live protocol renewal authorization required")
    result={"schema":PLAN,"profile":"SYNTHETIC_RESEARCH_ONLY",
        "predecessor_protocol_hash":predecessor["protocol_hash"],
        "successor_protocol_hash":successor["protocol_hash"],
        "predecessor_final_deadline":old_end,"successor_first_observation":new_start,
        "authorization_ref":authorization_ref,
        "declaration_matches":{k:old[k]==new[k] for k in
            ("study_id","actors","population_definition","purpose","relation","behavior")},
        "boundary_policy":"DRAIN_PREDECESSOR_BEFORE_PROSPECTIVE_SUCCESSOR_ISSUANCE",
        "model_policy":"INDEPENDENT_INITIALIZATION_NO_CROSS_PROTOCOL_TARGETS",
        "withdrawal_policy":"BLOCK_LINEAGE_ON_PREDECESSOR_WITHDRAWAL_NO_CROSS_SCOPE_ERASURE",
        "actor_identity_established":False,"cross_protocol_comparability_established":False,
        "authorization_externally_verified":False,"qualification_status":"NOT_ESTABLISHED"}
    result["plan_hash"]=_digest(result)
    return result


def _verify_config(config):
    # Each segment has exactly the same registration as the existing
    # single-protocol window supervisor. No alternate prediction API.
    windows._validate_registration(config["window_plans"],config["monitor_plans"],
        config["lifecycle_plans"],config["checkpoint_budget_bytes"])
    return config["window_plans"][0]["frozen"]


class _ArchivedGate:
    """Authenticate retired governance in the existing bounded manifest.

    Live IPC is explicit when an address is supplied. An address of None
    selects the authoritative local journal under its existing writer
    lock. Never switch authority on connection failure.
    """
    def __init__(self,owner,pins):
        if len(pins)!=len(owner.plans[0]["frozen"]["protocol"]["waves"]):
            raise ValueError("renewal requires all predecessor deadline pins")
        self.owner=owner
        self.pins=deepcopy(pins)
        self.verified=False

    @contextmanager
    def _sample(self):
        reader=self.owner.reader
        if reader._address is not None:
            yield reader._sample_head(),None,"LIVE_SERVICE"
            return
        with _locked_store(reader._root) as root:
            if cp._private_directory(root)!=list(reader._identity):
                raise ValueError("live observation directory identity or ownership changed")
            paths=receipts._paths(root)
            if len(paths)>bridge.MAX_CHECKPOINTS:
                raise ValueError("journal bridge checkpoint budget exceeded")
            if any(path.name!=f"{i:08d}.json" for i,path in enumerate(paths)):
                raise ValueError("observation checkpoint sequence has a gap")
            # Exact file bytes, not timestamps or stat metadata, establish
            # whether the complete authenticated prefix is unchanged.
            files=[_file_hash(path) for path in paths]
            yield None,files,"LOCKED_JOURNAL"

    def _read_locked_head(self,sequence):
        reader=self.owner.reader
        root=reader._root
        initial=receipts._read_checkpoint(root/"00000000.json",0)
        frozen=initial["frozen"]
        if frozen!=self.owner.plans[0]["frozen"]:
            raise ValueError("store protocol differs from frozen network forecast plan")
        saved=initial if sequence==0 else receipts._read_checkpoint(
            root/f"{sequence:08d}.json",sequence)
        # Only sequence zero carries the frozen protocol. Reconstruct the
        # original inspected receipt under the still-held source lock.
        receipt=receipts._receipt({"head":saved,"frozen":frozen},saved,"INSPECTED")
        return reader._checked_head(receipt)

    def _summary(self,head):
        owner=self.owner
        return {"sampled_head":deepcopy(head),
            "checkpoint_bytes":sum(item["bytes"] for item in owner.metadata)+
                (owner.root/windows.FILENAME).stat().st_size,
            "windows":[{"report_hash":item["report_hash"]} for item in owner.metadata]}

    def verify(self):
        owner=self.owner
        if owner.closed or owner.failed:
            raise ValueError("window supervisor is closed or failed; reopen explicitly")
        try:
            with self._sample() as (sample,files,authority):
                index=owner.manifest["archive"]
                prior=owner.manifest["anchor"]
                sequence=len(files)-1 if sample is None else sample[1]["sequence"]
                if prior is not None and sequence<prior["sequence"]:
                    raise ValueError("archived observation head moved backwards")
                if sequence>=bridge.MAX_CHECKPOINTS:
                    raise ValueError("journal bridge checkpoint budget exceeded")
                same=index is not None and sequence==prior["sequence"]
                if sample is not None:
                    receipt,head=sample
                    if same and (head!=prior or _digest(receipt)!=index["receipt_hash"]):
                        raise ValueError("archived observation receipt differs at unchanged sequence")
                # Each new process verifies the exact previously indexed
                # bytes. Locked local governance always checks them; live
                # unchanged-head checks retain the immutable-source contract.
                if files is None and (not same or not self.verified):
                    files=[_file_hash(owner.reader._root/f"{i:08d}.json")
                        for i in range(sequence+1)]
                if index is not None and files is not None:
                    previous=index["files"]
                    if len(previous)!=prior["sequence"]+1 or files[:len(previous)]!=previous:
                        raise ValueError("authenticated archived receipt prefix differs")
                if same:
                    # For locked journals the complete ordered byte hashes
                    # match under the writer lock. The authenticated index
                    # already identifies the verified nonwithdrawn head;
                    # decoding the initial and final JSON again adds no
                    # information. Live service checks still use its actual
                    # inspected receipt and withdrawal flag.
                    head=prior if sample is None else head
                    if (owner.manifest["cursors"]!=self.pins or index["children"]!=owner.metadata or
                            owner.manifest["withdrawn"] or
                            (sample is not None and receipt["withdrawal_seen"]) or
                            any(item["withdrawn"] or item["report_hash"] is None for item in owner.metadata)):
                        raise ValueError("authenticated archived governance identity differs")
                    mode="UNCHANGED_HEAD" if self.verified else "AUTHENTICATED_INDEX"
                    self.verified=True
                    return self._summary(head),mode,0,authority
                # New/unindexed head: decode the actual locked head if
                # needed, then exact replay checks pins, child anchors and
                # sticky withdrawal before index publication.
                if sample is None:
                    sample=self._read_locked_head(sequence)
                owner._refresh(self.pins,sample=sample,archive_files=files)
                head=sample[1]
                self.verified=True
                return self._summary(head),"EXACT_REPLAY",head["sequence"]+1,authority
        finally:
            cp._release_reader(owner.reader)


def _binding(plan,owner,pins,report,policy):
    return {"renewal_plan_hash":plan["plan_hash"],
        "predecessor_owner_hash":_digest(owner.binding),
        "predecessor_final_pin":deepcopy(pins[-1]),
        "predecessor_report_hashes":[w["report_hash"] for w in report["windows"]],
        "chain_policy":deepcopy(policy)}


def _chain_policy(generations,renewal_plans,predecessor_cursors,generation_limit,chain_budget_bytes):
    if (type(generations) is not list or type(renewal_plans) is not list or
            type(predecessor_cursors) is not list or type(generation_limit) is not int or
            not 2<=len(generations)<=generation_limit<=MAX_GENERATIONS or
            len(renewal_plans)!=len(generations)-1 or
            len(predecessor_cursors)!=len(renewal_plans)):
        raise ValueError("invalid registered generation capacity or renewal chain")
    if generations[-1]["address"] is None:
        raise ValueError("active protocol tip requires a live observation service")
    frozen=[_verify_config(config) for config in generations]
    hashes=[f["protocol_hash"] for f in frozen]
    if len(set(hashes))!=len(hashes):
        raise ValueError("protocol renewal chain requires distinct generations")
    for i,plan in enumerate(renewal_plans):
        if plan!=freeze_network_protocol_renewal(frozen[i],frozen[i+1],
                authorization_ref=plan["authorization_ref"]):
            raise ValueError("network protocol renewal plan does not replay exactly")
    reserved=sum(config["checkpoint_budget_bytes"] for config in generations)
    if type(chain_budget_bytes) is not int or chain_budget_bytes<reserved:
        raise ValueError("registered generation budgets exceed chain byte budget")
    roots=[Path(config[k]).resolve() for config in generations
        for k in ("path","checkpoint_directory")]
    for i,root in enumerate(roots):
        if any(root.is_relative_to(other) or other.is_relative_to(root) for other in roots[:i]):
            raise ValueError("protocol renewal requires disjoint source and checkpoint directories")
    for config in generations:
        key=Path(config["key_path"]).resolve()
        if any(key.is_relative_to(root) for root in roots):
            raise ValueError("protocol renewal keys must be outside all registered stores")
    # The same capacity/budget is authenticated at every appended link.
    # Do not include the current chain length: extending within the
    # originally reserved capacity must preserve all earlier identities.
    return {"generation_limit":generation_limit,"chain_budget_bytes":chain_budget_bytes}


class _ProtocolRenewal:
    def __init__(self,plans,owners,gates,bindings,policy):
        self.plans=deepcopy(plans)
        self.owners=owners
        self.gates=gates
        self.bindings=deepcopy(bindings)
        self.policy=deepcopy(policy)
        self.failed=False
        self.closed=False

    def refresh(self,*,cursors):
        """Verify every ancestor, in order, before publishing the tip."""
        if self.closed or self.failed:
            raise ValueError("protocol renewal is closed or failed; reopen explicitly")
        self.failed=True
        try:
            ancestors=[]
            for plan,gate,binding in zip(self.plans,self.gates,self.bindings):
                owner=gate.owner
                report,verification,replayed,authority=gate.verify()
                if _binding(plan,owner,gate.pins,report,self.policy)!=binding:
                    raise ValueError("authenticated predecessor handoff identity differs")
                ancestors.append({"protocol_hash":owner.plans[0]["frozen"]["protocol_hash"],
                    "sampled_head":report["sampled_head"],"checkpoint_bytes":report["checkpoint_bytes"],
                    "report_hashes":[w["report_hash"] for w in report["windows"]],
                    "governance_verification":verification,"replayed_receipt_count":replayed,
                    "governance_source":authority})
            tip=self.owners[-1].refresh(cursors=cursors)
            result={"schema":REPORT,"profile":"SYNTHETIC_RESEARCH_ONLY",
                "generation_count":len(self.owners),"generation_limit":self.policy["generation_limit"],
                "renewal_plan_hashes":[p["plan_hash"] for p in self.plans],
                "handoffs":deepcopy(self.bindings),"ancestors":ancestors,"successor":tip,
                "checkpoint_bytes":sum(a["checkpoint_bytes"] for a in ancestors)+tip["checkpoint_bytes"],
                "reserved_checkpoint_bytes":sum(owner.budget for owner in self.owners),
                "chain_budget_bytes":self.policy["chain_budget_bytes"],
                "resident_ancestor_readers":0,
                "actor_identity_established":False,
                "cross_protocol_comparability_established":False,
                "cross_protocol_forecast_or_score":False,
                "qualification_status":"NOT_ESTABLISHED"}
            result["result_hash"]=_digest(result)
            self.failed=False
            return result
        finally:
            if self.failed:
                for owner in reversed(self.owners):
                    owner.close()

    def close(self):
        self.closed=True


@contextmanager
def open_network_protocol_renewal(*,renewal_plans,generations,predecessor_cursors,
        generation_limit,chain_budget_bytes,mode):
    """Own a finite chain and initialize/resume only its current tip.

    All earlier generations must already exist and be drained. A new tip
    requires an empty source. Every authenticated successor binding commits
    to the immediately prior owner's binding (which includes its own link)
    and the same declared chain capacity. Locks remain held until exit.
    """
    if mode not in ("initialize","resume"):
        raise ValueError("protocol renewal mode must be initialize or resume")
    policy=_chain_policy(generations,renewal_plans,predecessor_cursors,
        generation_limit,chain_budget_bytes)
    with ExitStack() as stack:
        owners=[]
        bindings=[]
        gates=[]
        binding=None
        for i,config in enumerate(generations):
            last=i==len(generations)-1
            if last and mode=="initialize":
                reader=_LiveObservationReader(config["path"],config["address"],
                    tls_config=config.get("tls_config"))
                try:
                    current=nf._read_network_points(reader,config["window_plans"][0],[])
                    if current["sequence"]!=0 or reader._state["withdrawal"]:
                        raise ValueError("renewal requires a genuinely empty successor source at initialization")
                finally:
                    cp._release_reader(reader)
            owner=stack.enter_context(windows.open_network_window_supervisor(**config,
                mode=mode if last else "resume",_renewal_binding=binding))
            owners.append(owner)
            if not last:
                gate=_ArchivedGate(owner,predecessor_cursors[i])
                report,_,_,_=gate.verify()
                binding=_binding(renewal_plans[i],owner,gate.pins,report,policy)
                bindings.append(binding)
                gates.append(gate)
        session=_ProtocolRenewal(renewal_plans,owners,gates,bindings,policy)
        try:
            yield session
        finally:
            session.close()
