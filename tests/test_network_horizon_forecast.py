"""Actual stopped and live R5 receipt forecasts of synthetic relation horizons."""
from contextlib import ExitStack
from copy import deepcopy
import json
import os
import subprocess
import sys
from time import monotonic,sleep,perf_counter_ns
from unittest.mock import patch
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
import unittest

from sociolab import observation_protocol as op
from sociolab import observation_store as receipts
from sociolab import network_horizon_forecast as network
from sociolab import network_monitor_study as study
from sociolab import network_monitor_calibration as calibration
from sociolab import network_adaptation_study as adaptation
from sociolab import network_adaptation_sensitivity as sensitivity
from sociolab import network_recovery_study as recovery
from sociolab import network_recovery_calibration as recovery_calibration
from sociolab import network_model_lifecycle as lifecycle
from sociolab import network_lifecycle_checkpoint as persistent
from sociolab import network_window_supervisor as windows
from sociolab import network_protocol_renewal as renewal
from sociolab import network_interference as interference
from sociolab import network_policy as policy
from sociolab import network_policy_diffusion as policy_diffusion
from sociolab import network_propagation_observation as propagation
from sociolab import network_propagation_topology as topology
from sociolab import observation_journal_bridge as bridge
from sociolab import network_tracking as tracking
from sociolab.observation_changes import CURSOR
from sociolab.observation_service import call_observation_service
from sociolab.semantic_llm import _digest
from test_observation_protocol import protocol, at, relation_rows
from test_observation_store import request, stream


@unittest.skipUnless(os.name=="posix","shared receipt store requires POSIX flock")
class NetworkHorizonForecastTests(unittest.TestCase):
    def _serve(self,live_path,address):
        child=subprocess.Popen([sys.executable,"-m","sociolab","observation","serve",
            str(live_path),str(address)],stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        def cleanup():
            if child.poll() is None:
                child.terminate()
            try:
                child.communicate(timeout=15)
            except subprocess.TimeoutExpired:
                child.kill()
                child.communicate()
        self.addCleanup(cleanup)
        def call(method,params):
            return call_observation_service(address,method,params)
        deadline=monotonic()+15
        while monotonic()<deadline and child.poll() is None:
            try:
                call("head",{})
                break
            except (FileNotFoundError,ConnectionRefusedError):
                sleep(.01)
        else:
            if child.poll() is not None:
                out,err=child.communicate()
                self.fail(f"live network service exited {child.returncode}: {out!r} {err!r}")
            self.fail("live network forecast service readiness deadline exceeded")
        return child,call

    def test_randomized_direct_and_spillover_known_truth_and_positivity(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        path=Path(temp.name)/"interference"
        frozen=op.freeze_observation_protocol(protocol())
        receipts.initialize_observation_store(path,frozen)
        edges={(0,1),(1,2),(2,3),(3,0)}
        def packet(i,kind,values):
            raw=op.observation_packet_template(frozen,stream=kind,wave_id=f"w{i}")
            raw.update(source_revision=f"{kind}-{i}",actor_status=["PRESENT"]*4,measurements=values)
            return raw
        def cursor(row):
            return {"schema":CURSOR,**{k:row[k] for k in ("protocol_hash","sequence","checkpoint_hash")}}
        _,rows=stream(path,
            request("rel-0","submit",at(7,.5),packet(0,"relation",relation_rows(edges))),
            request("beh-0","submit",at(7,1),packet(0,"behavior",[1,2,4,5])),
            request("close-0","advance",at(7,2)))
        options={"baseline_wave_id":"w0","baseline_cursor":cursor(rows[-1]),
            "treatment_at":at(8),"outcome_at":at(14),"treated_counts":[1,2,3],
            "direct_effect":2,"spillover_effect":3,"seeds":[81231,81232],"replicates":512}
        plan=interference.freeze_network_interference_plan(path,frozen,**options)
        restricted=interference.freeze_network_interference_plan(path,frozen,
            **{**options,"treated_counts":[0,4]})
        with self.assertRaisesRegex(ValueError,"follow baseline"):
            interference.freeze_network_interference_plan(path,frozen,
                **{**options,"treatment_at":at(7)})
        actual=interference.run_network_interference_study(path,plan)
        blocked=interference.run_network_interference_study(path,restricted)
        self.assertEqual(actual["allocation_count"],14)
        self.assertEqual(actual["allocation_draw_count"],1024)
        self.assertEqual(actual["condition_draw_count"],3072)
        self.assertEqual(blocked["allocation_count"],2)
        def rational(n,d=1):
            return {"numerator":n,"denominator":d}
        for cell in ("00","11"):
            self.assertEqual(actual["exposure_support"][cell],{"supported_actor_count":4,
                "minimum_probability":rational(3,14),"maximum_probability":rational(3,14)})
        for cell in ("01","10"):
            self.assertEqual(actual["exposure_support"][cell],{"supported_actor_count":4,
                "minimum_probability":rational(2,7),"maximum_probability":rational(2,7)})
            self.assertEqual(blocked["exposure_support"][cell]["supported_actor_count"],0)
        # Independent finite allocation arithmetic on this declared directed
        # cycle. Do not call the production exposure or HT helpers.
        from fractions import Fraction
        from itertools import product
        feasible=[z for z in product((0,1),repeat=4) if 1<=sum(z)<=3]
        for name,d,s in (("null",0,0),("direct_only",2,0),("spillover_only",0,3)):
            result=actual["conditions"][name]
            rows_by_cell={cell:[] for cell in ("00","01","10","11")}
            for z in feasible:
                observed=[str(z[i])+str(z[(i+1)%4]) for i in range(4)]
                values=[b+d*z[i]+s*z[(i+1)%4] for i,b in enumerate((1,2,4,5))]
                for cell,denom in (("00",3),("01",4),("10",4),("11",3)):
                    rows_by_cell[cell].append(Fraction(14*sum(v for e,v in zip(observed,values)
                        if e==cell),4*denom))
            for cell,values in rows_by_cell.items():
                exact=result["exposure_means"][cell]
                truth=3+d*int(cell[0])+s*int(cell[1])
                self.assertEqual(exact["truth"],rational(truth))
                self.assertEqual(exact["expectation"],rational(truth))
                spread=sum((v-truth)**2 for v in values)/len(values)
                self.assertEqual(exact["variance"],rational(spread.numerator,spread.denominator))
            for k,hi,lo,truth in (("direct_without_neighbor","10","00",d),
                    ("direct_with_neighbor","11","01",d),
                    ("spillover_untreated","01","00",s),
                    ("spillover_treated","11","10",s)):
                values=[a-b for a,b in zip(rows_by_cell[hi],rows_by_cell[lo])]
                exact=result["contrasts"][k]
                self.assertEqual(exact["expectation"],rational(truth))
                self.assertEqual(exact["truth"],rational(truth))
                spread=sum((v-truth)**2 for v in values)/len(values)
                self.assertEqual(exact["variance"],rational(spread.numerator,spread.denominator))
                for block in result["seed_blocks"]:
                    row=block["contrasts"][k]
                    self.assertEqual(row["draw_count"],512)
                    # Match the canonical integer-mask allocation order
                    # using an independent tuple-based reference.
                    ordered=sorted(zip(feasible,values),key=lambda pair:
                        sum(bit<<i for i,bit in enumerate(pair[0])))
                    rng=Random(block["seed"])
                    sampled=[ordered[rng.randrange(14)][1] for _ in range(512)]
                    from statistics import variance
                    self.assertAlmostEqual(row["mean"],float(sum(sampled)/512))
                    self.assertAlmostEqual(row["sample_standard_error"],(float(variance(sampled))/512)**.5)
                    self.assertAlmostEqual(row["exact_design_standard_error"],(float(spread)/512)**.5)
                self.assertEqual(blocked["conditions"][name]["contrasts"][k]["status"],"NOT_ESTIMABLE")
                self.assertIsNone(blocked["conditions"][name]["contrasts"][k]["expectation"])
        self.assertFalse(actual["empirical_causal_effect_identified"])
        self.assertFalse(actual["observed_treatment_outcomes_admitted"])
        # Later partial observations cannot alter the old synthetic design.
        behavior=packet(1,"behavior",[1,2,4,5])
        _,rows=stream(path,request("rel-1","submit",at(14,.5),
            packet(1,"relation",relation_rows(edges,unknown=[(0,1)]))),
            request("beh-1","submit",at(14,1),behavior),request("close-1","advance",at(14,2)))
        self.assertEqual(interference.run_network_interference_study(path,plan),actual)
        with self.assertRaisesRegex(ValueError,"actual baseline head"):
            interference.freeze_network_interference_plan(path,frozen,**options)
        with self.assertRaisesRegex(ValueError,"complete baseline"):
            interference.freeze_network_interference_plan(path,frozen,**{**options,
                "baseline_wave_id":"w1","baseline_cursor":cursor(rows[-1]),
                "treatment_at":at(15),"outcome_at":at(21)})
        previous=next(s["active_packet_hash"] for s in rows[-1]["slots"]
            if s["wave_id"]=="w1" and s["stream"]=="behavior")
        withdrawn={**behavior,"source_revision":"behavior-1-withdrawn",
            "actor_status":["WITHDRAWN","PRESENT","PRESENT","PRESENT"],"measurements":[None,2,4,5]}
        stream(path,request("withdraw","revise",at(15),withdrawn,
            predecessor=previous,review="synthetic-review:withdrawal"))
        with self.assertRaisesRegex(ValueError,"withdrawal requires governance review"):
            interference.run_network_interference_study(path,plan)
        print("NETWORK_RANDOMIZED_INTERFERENCE_JSON="+json.dumps({
            "plan_hash":plan["plan_hash"],"report":actual,
            "restricted_support":blocked["exposure_support"],
            "restricted_contrasts":blocked["conditions"]["null"]["contrasts"],
            "independent_exact_mean_variance_checks":True,
            "partial_baseline_and_withdrawal_rejected":True},sort_keys=True),flush=True)

    def test_recorded_interference_assignment_receipt_outcome_and_missingness(self):
        from fractions import Fraction
        from itertools import product
        from statistics import variance
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root=Path(temp.name)
        path=root/"baseline"
        spec=protocol()
        spec["retention_until"]=at(100)
        frozen=op.freeze_observation_protocol(spec)
        receipts.initialize_observation_store(path,frozen)
        edges={(0,1),(1,2),(2,3),(3,0)}
        def packet(protocol,kind,wave,values,*,unknown=()):
            raw=op.observation_packet_template(protocol,stream=kind,wave_id=wave)
            raw.update(source_revision=f"{kind}-{wave}",actor_status=[
                "UNKNOWN" if i in unknown else "PRESENT" for i in range(4)],measurements=values)
            return raw
        def cursor(row):
            return {"schema":CURSOR,**{k:row[k] for k in ("protocol_hash","sequence","checkpoint_hash")}}
        _,rows=stream(path,
            request("baseline-rel","submit",at(7,.5),packet(frozen,"relation","w0",relation_rows(edges))),
            request("baseline-beh","submit",at(7,1),packet(frozen,"behavior","w0",[1,2,4,5])),
            request("baseline-close","advance",at(7,2)))
        baseline_pin=cursor(rows[-1])
        protocols={}
        sources={}
        for role,offset,variable,maximum in (("assignment",0,"assigned_treatment",1),
                ("receipt",1,"received_treatment",1),("outcome",2,"task_score",10)):
            source=protocol()
            source["study_id"]=f"interference-{role}"
            source["registered_at"]=at(7,3)
            source["authorization"]["decision_at"]=at(7,3)
            source["retention_until"]=at(100)
            source["relation"]["source_system"]=f"{role}-unused-relation"
            source["behavior"]["source_system"]=f"{role}-observer"
            source["behavior"]["definition"]=f"Separate synthetic {variable} measurement."
            scale=source["behavior"]["specification"]["behavior"]
            scale.update(variable=variable,minimum=0,maximum=maximum,
                measurement_reference=f"synthetic:{variable}")
            source["waves"]=[{"wave_id":f"t{i}","time_index":i,
                "observed_at":at(8+4*i+offset),"receipt_deadline":at(8+4*i+offset,2)}
                for i in range(8)]
            protocols[role]=op.freeze_observation_protocol(source)
            sources[role]=root/role
            receipts.initialize_observation_store(sources[role],protocols[role])
        options={"baseline_wave_id":"w0","baseline_cursor":baseline_pin,"sources":sources,
            "source_protocols":protocols,"treated_counts":[1,2,3],"seed":32781,
            "analysis_trial_counts":[4,8]}
        plan=interference.freeze_recorded_interference_plan(path,frozen,**options)
        alternative=interference.freeze_recorded_interference_plan(path,frozen,
            **{**options,"seed":32782})
        self.assertNotEqual(alternative["allocation_draw_hash"],plan["allocation_draw_hash"])
        with self.assertRaisesRegex(ValueError,"disjoint"):
            interference.freeze_recorded_interference_plan(path,frozen,
                **{**options,"sources":{**sources,"receipt":sources["assignment"]}})
        with self.assertRaisesRegex(ValueError,"distinct study and source"):
            interference.freeze_recorded_interference_plan(path,frozen,
                **{**options,"source_protocols":{**protocols,"receipt":protocols["assignment"]}})
        # Independently generate only the actual records, not the estimator
        # inputs or the reference distribution using production helpers.
        allocations=sorted((z for z in product((0,1),repeat=4) if 1<=sum(z)<=3),
            key=lambda z:sum(bit<<i for i,bit in enumerate(z)))
        rng=Random(options["seed"])
        draws=[allocations[rng.randrange(14)] for _ in range(8)]
        pins={role:[] for role in protocols}
        actual_rows=[]
        def record(role,i,values,unknown=()):
            day=8+4*i+("assignment","receipt","outcome").index(role)
            wid=f"t{i}"
            raw=packet(protocols[role],"behavior",wid,values,unknown=unknown)
            _,result=stream(sources[role],request(f"{role}-{i}","submit",at(day,1),raw),
                request(f"close-{i}","advance",at(day,2)))
            pins[role].append(cursor(result[-1]))
            return raw,result[-1]
        for i,z in enumerate(draws):
            uptake=list(z)
            if i==1:
                j=z.index(1)
                uptake[j]=0
                k=z.index(0)
                uptake[k]=1
            y=[b+uptake[j]+2*uptake[(j+1)%4] for j,b in enumerate((1,2,4,5))]
            observed_uptake=uptake[:]
            if i==2:
                observed_uptake[0]=None
            if i==5:
                y[1]=None
            record("assignment",i,list(z))
            record("receipt",i,observed_uptake,unknown=[j for j,v in enumerate(observed_uptake) if v is None])
            last_packet,last_receipt=record("outcome",i,y,unknown=[j for j,v in enumerate(y) if v is None])
            actual_rows.append((z,observed_uptake,y))
            if i==3:
                first_pins=deepcopy(pins)
                first=interference.evaluate_recorded_interference(path,plan,sources=sources,cursors=pins)
                self.assertFalse(first["full_schedule"])
                self.assertEqual(first["record_counts"]["assigned_not_received"],1)
                self.assertEqual(first["record_counts"]["unassigned_received"],1)
                self.assertEqual(first["record_counts"]["receipt_unknown"],1)
                self.assertEqual(first["record_counts"]["outcome_unknown"],0)
                self.assertEqual(first["received_treatment_effect_status"],"NOT_IDENTIFIED")
        complete=interference.evaluate_recorded_interference(path,plan,sources=sources,cursors=pins)
        self.assertTrue(complete["full_schedule"])
        self.assertEqual(complete["record_counts"]["outcome_unknown"],1)
        self.assertEqual(interference.evaluate_recorded_interference(path,plan,
            sources=sources,cursors=first_pins),first)
        with self.assertRaisesRegex(ValueError,"before any source collection"):
            interference.freeze_recorded_interference_plan(path,frozen,**options)
        with self.assertRaisesRegex(ValueError,"equal analysis prefix"):
            interference.evaluate_recorded_interference(path,plan,sources=sources,
                cursors={**pins,"outcome":pins["outcome"][:-1]})
        with self.assertRaisesRegex(ValueError,"exact replayed commit"):
            interference.evaluate_recorded_interference(path,plan,sources=sources,
                cursors={**pins,"outcome":pins["receipt"]})
        def rational(value):
            return {"numerator":value.numerator,"denominator":value.denominator}
        # Independent exact arithmetic for every registered look, including
        # the realized-estimator range after outcome loss. No trial dropping.
        for n,report in ((4,first),(8,complete)):
            low={cell:[] for cell in ("00","01","10","11")}
            high={cell:[] for cell in low}
            missing={cell:0 for cell in low}
            for z,uptake,y in actual_rows[:n]:
                e=[str(z[j])+str(z[(j+1)%4]) for j in range(4)]
                for cell,denom in (("00",3),("01",4),("10",4),("11",3)):
                    values=[v for k,v in zip(e,y) if k==cell]
                    low[cell].append(Fraction(14*sum(0 if v is None else v for v in values),4*denom))
                    high[cell].append(Fraction(14*sum(10 if v is None else v for v in values),4*denom))
                    missing[cell]+=sum(v is None for v in values)
            self.assertEqual(report["missing_outcomes_by_assignment_exposure"],missing)
            for name,hi,lo in (("direct_without_neighbor","10","00"),("direct_with_neighbor","11","01"),
                    ("spillover_untreated","01","00"),("spillover_treated","11","10")):
                a=[x-y for x,y in zip(low[hi],high[lo])]
                b=[x-y for x,y in zip(high[hi],low[lo])]
                result=report["assignment_exposure_contrasts"][name]
                self.assertEqual(result["realized_estimator_range"],
                    {"lower":rational(sum(a)/n),"upper":rational(sum(b)/n)})
                if missing[hi] or missing[lo]:
                    self.assertEqual(result["status"],"NOT_ESTIMABLE")
                    self.assertIsNone(result["estimate"])
                    self.assertIsNone(result["sample_standard_error"])
                else:
                    self.assertEqual(result["estimate"],rational(sum(a)/n))
                    self.assertAlmostEqual(result["sample_standard_error"],(float(variance(a))/n)**.5)
            self.assertFalse(report["empirical_causal_effect_identified"])
            self.assertFalse(report["assignment_exposure_sufficiency_verified"])
        # Both plans were genuinely frozen before collection. The other
        # randomization must fail on the actual recorded assignments.
        with self.assertRaisesRegex(ValueError,"recorded assignment differs from registered random draw"):
            interference.evaluate_recorded_interference(path,alternative,sources=sources,cursors=pins)
        tampered=deepcopy(plan)
        tampered["seed"]+=1
        tampered["plan_hash"]=_digest({k:v for k,v in tampered.items() if k!="plan_hash"})
        with self.assertRaisesRegex(ValueError,"does not replay exactly"):
            interference.evaluate_recorded_interference(path,tampered,sources=sources,cursors=pins)
        # A late correction cannot replace the pinned outcome, while a
        # sticky withdrawal in any source blocks all later evaluations.
        prior=next(x["active_packet_hash"] for x in last_receipt["slots"]
            if x["wave_id"]=="t7" and x["stream"]=="behavior")
        corrected={**last_packet,"source_revision":"outcome-corrected","measurements":[2,2,2,2]}
        _,[revision]=stream(sources["outcome"],request("late","revise",at(39),corrected,
            predecessor=prior,review="synthetic-review:correction"))
        self.assertEqual(interference.evaluate_recorded_interference(path,plan,sources=sources,cursors=pins),
            complete)
        prior=next(x["active_packet_hash"] for x in revision["slots"]
            if x["wave_id"]=="t7" and x["stream"]=="behavior")
        withdrawn={**corrected,"source_revision":"outcome-withdrawn",
            "actor_status":["WITHDRAWN","PRESENT","PRESENT","PRESENT"],"measurements":[None,2,2,2]}
        stream(sources["outcome"],request("withdraw","revise",at(40),withdrawn,
            predecessor=prior,review="synthetic-review:withdrawal"))
        with self.assertRaisesRegex(ValueError,"withdrawal requires governance review"):
            interference.evaluate_recorded_interference(path,plan,sources=sources,cursors=pins)
        print("NETWORK_RECORDED_INTERFERENCE_JSON="+json.dumps({
            "plan_hash":plan["plan_hash"],"interim":first,"final":complete,
            "independent_exact_record_arithmetic":True,"late_revision_preserved_pins":True,
            "mismatched_registered_draw_rejected":True,"withdrawal_blocked":True},sort_keys=True),flush=True)

    def test_fixed_budget_counterfactual_policy_value_and_recorded_support(self):
        from fractions import Fraction
        from itertools import combinations
        from statistics import variance
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root=Path(temp.name)
        path=root/"baseline"
        spec=protocol()
        spec["actors"]=[f"p-{i:016x}" for i in range(1,7)]
        spec["retention_until"]=at(100)
        frozen=op.freeze_observation_protocol(spec)
        receipts.initialize_observation_store(path,frozen)
        edges={(i,j) for i in range(6) for j in range(6)
            if i!=j and i//3==j//3}|{(2,3)}
        behavior=[3,4,5,3,4,5]
        def packet(f,kind,wid,values):
            raw=op.observation_packet_template(f,stream=kind,wave_id=wid)
            raw.update(source_revision=f"{kind}-{wid}",actor_status=[
                "UNKNOWN" if kind=="behavior" and v is None else "PRESENT" for v in values],
                measurements=values)
            return raw
        def cursor(row):
            return {"schema":CURSOR,**{k:row[k] for k in ("protocol_hash","sequence","checkpoint_hash")}}
        _,rows=stream(path,
            request("rel","submit",at(7,.5),packet(frozen,"relation","w0",relation_rows(edges,n=6))),
            request("beh","submit",at(7,1),packet(frozen,"behavior","w0",behavior)),
            request("close","advance",at(7,2)))
        protocols={}
        sources={}
        for role,offset,variable,maximum in (("assignment",0,"assigned_treatment",1),
                ("receipt",1,"received_treatment",1),("outcome",2,"task_score",10)):
            src=deepcopy(spec)
            src["study_id"]=f"policy-{role}"
            src["registered_at"]=at(7,3)
            src["authorization"]["decision_at"]=at(7,3)
            src["relation"]["source_system"]=f"{role}-unused-relation"
            src["behavior"]["source_system"]=f"{role}-observer"
            src["behavior"]["specification"]["behavior"].update(
                variable=variable,minimum=0,maximum=maximum,measurement_reference=f"synthetic:{variable}")
            src["waves"]=[{"wave_id":f"t{i}","time_index":i,
                "observed_at":at(8+4*i+offset),"receipt_deadline":at(8+4*i+offset,2)}
                for i in range(8)]
            protocols[role]=op.freeze_observation_protocol(src)
            sources[role]=root/role
            receipts.initialize_observation_store(sources[role],protocols[role])
        record=interference.freeze_recorded_interference_plan(path,frozen,
            baseline_wave_id="w0",baseline_cursor=cursor(rows[-1]),sources=sources,
            source_protocols=protocols,treated_counts=[2],seed=71123,analysis_trial_counts=[4,6,8])
        options={"sources":sources,"budget":2,"groups":[[0,1,2],[3,4,5]],
            "direct_effect":1,"spillover_effect":2}
        plan=policy.freeze_network_policy_plan(path,record,**options)
        scenarios=[
            {"scenario_id":"positive_any","exposure":"ANY_OUTGOING","group_direct":[1,1],"group_spillover":[2,2]},
            {"scenario_id":"mixed_any","exposure":"ANY_OUTGOING","group_direct":[2,0],"group_spillover":[1,-1]},
            {"scenario_id":"count_reverse","exposure":"COUNT_OUTGOING","group_direct":[0,2],"group_spillover":[-1,1]},
            {"scenario_id":"adverse_any","exposure":"ANY_OUTGOING","group_direct":[1,1],"group_spillover":[-2,-2]}]
        sensitivity_options={"sources":sources,"scenarios":scenarios,"precision_trial_counts":[8,16]}
        sensitivity_plan=policy.freeze_network_policy_sensitivity(path,plan,**sensitivity_options)
        diffusion_plan=policy_diffusion.freeze_network_policy_diffusion(path,sensitivity_plan,
            sources=sources,thresholds=[.25,.5,1.0],steps=3,random_seed=81277)
        adoption_protocols=[]
        adoption_sources=[]
        for step in range(4):
            src=deepcopy(spec)
            src["study_id"]=f"propagation-{step}"
            src["registered_at"]=at(7,3)
            src["authorization"]["decision_at"]=at(7,3)
            src["relation"]["source_system"]=f"adoption-{step}-unused-relation"
            src["behavior"]["source_system"]=f"adoption-{step}-observer"
            src["behavior"]["definition"]="Independent synthetic binary adoption measurement."
            src["behavior"]["specification"]["behavior"].update(variable="adoption_state",
                minimum=0,maximum=1,measurement_reference="synthetic:adoption-state")
            src["waves"]=[{"wave_id":f"t{i}","time_index":i,
                "observed_at":at(9+4*i,3+6*step),"receipt_deadline":at(9+4*i,4+6*step)}
                for i in range(8)]
            f=op.freeze_observation_protocol(src)
            source=root/f"adoption-{step}"
            receipts.initialize_observation_store(source,f)
            adoption_protocols.append(f)
            adoption_sources.append(source)
        propagation_options={"sources":sources,"adoption_sources":adoption_sources}
        propagation_plan=propagation.freeze_propagation_observation_plan(path,diffusion_plan,
            **propagation_options,adoption_protocols=adoption_protocols)
        graph_spec=deepcopy(spec)
        graph_spec["study_id"]="rolling-propagation-topology"
        graph_spec["registered_at"]=at(7,3)
        graph_spec["authorization"]["decision_at"]=at(7,3)
        graph_spec["relation"]["source_system"]="rolling-opportunity-observer"
        graph_spec["behavior"]["source_system"]="rolling-unused-behavior"
        graph_spec["waves"]=[{"wave_id":f"t{i}","time_index":i,
            "observed_at":at(7+4*i,4),"receipt_deadline":at(7+4*i,6)} for i in range(8)]
        graph_protocol=op.freeze_observation_protocol(graph_spec)
        graph_source=root/"rolling-topology"
        receipts.initialize_observation_store(graph_source,graph_protocol)
        graph_options={**propagation_options,"topology_source":graph_source}
        graph_plan=topology.freeze_rolling_topology_plan(path,propagation_plan,
            **graph_options,topology_protocol=graph_protocol)
        with self.assertRaisesRegex(ValueError,"disjoint"):
            topology.freeze_rolling_topology_plan(path,propagation_plan,
                **{**graph_options,"topology_source":adoption_sources[0]},topology_protocol=graph_protocol)
        wrong_spec=deepcopy(graph_spec)
        wrong_spec["waves"][0]["receipt_deadline"]=at(8,1)
        wrong_protocol=op.freeze_observation_protocol(wrong_spec)
        with self.assertRaisesRegex(ValueError,"before|between"):
            topology.freeze_rolling_topology_plan(path,propagation_plan,
                **graph_options,topology_protocol=wrong_protocol)
        monitor_options={"reference_trials":2,"rolling_trials":2,"brier_increase_bp":1000,
            "coverage_drop_bp":1000,"calibration_gap_increase_bp":1000,"gain_drop_bp":1000}
        rolling_monitor=topology.freeze_rolling_monitor_plan(graph_plan,**monitor_options)
        with self.assertRaisesRegex(ValueError,"disjoint monitoring window"):
            topology.freeze_rolling_monitor_plan(graph_plan,**{**monitor_options,"rolling_trials":3})
        with self.assertRaisesRegex(ValueError,"basis points"):
            topology.freeze_rolling_monitor_plan(graph_plan,**{**monitor_options,"brier_increase_bp":0})
        graph_pins=[]
        saved_graphs=[]
        live_addresses={"assignment":root/"as.sock","receipt":root/"rc.sock",
            "topology":root/"gt.sock","adoption":[root/f"a{i}.sock" for i in range(4)]}
        services=[]
        live_adoption_calls=[]
        def start_live_sources():
            self.assertFalse(services)
            for role in ("assignment","receipt"):
                services.append(self._serve(sources[role],live_addresses[role]))
            services.append(self._serve(graph_source,live_addresses["topology"]))
            for source,address in zip(adoption_sources,live_addresses["adoption"]):
                child,call=self._serve(source,address)
                services.append((child,call))
                live_adoption_calls.append(call)
        def stop_live_sources():
            for child,call in services:
                call("shutdown",{})
            for child,call in services:
                out,err=child.communicate(timeout=20)
                self.assertEqual(child.returncode,0,(out,err))
            services.clear()
            live_adoption_calls.clear()
        rolling_forecasts=[]
        rolling_reference=[]
        with self.assertRaisesRegex(ValueError,"disjoint"):
            propagation.freeze_propagation_observation_plan(path,diffusion_plan,
                sources=sources,adoption_sources=[sources["outcome"]]+adoption_sources[1:],
                adoption_protocols=adoption_protocols)
        with self.assertRaisesRegex(ValueError,"distinct study and source"):
            propagation.freeze_propagation_observation_plan(path,diffusion_plan,
                **propagation_options,adoption_protocols=[adoption_protocols[0]]*4)
        with self.assertRaisesRegex(ValueError,"thresholds"):
            policy_diffusion.freeze_network_policy_diffusion(path,sensitivity_plan,
                sources=sources,thresholds=[.5,.5],steps=3,random_seed=81277)
        with self.assertRaisesRegex(ValueError,"response law exceeds"):
            invalid=deepcopy(scenarios)
            invalid[2]["group_spillover"]=[-100,100]
            policy.freeze_network_policy_sensitivity(path,plan,**{**sensitivity_options,"scenarios":invalid})
        unsupported=policy.freeze_network_policy_plan(path,record,**{**options,"budget":3})
        with self.assertRaisesRegex(ValueError,"partition"):
            policy.freeze_network_policy_plan(path,record,**{**options,"groups":[[0,1,2],[2,3,4,5]]})
        # Independent tuple enumeration, fixed before seeing outcome values.
        feasible=sorted(combinations(range(6),2),key=lambda z:sum(1<<i for i in z))
        def covered(z):
            return sum(any((i,j) in edges for j in z) for i in range(6))
        balanced=[z for z in feasible if z[0]<3<=z[1]]
        supports={"uniform":feasible,"incoming_degree":[(0,3)],
            "directed_betweenness":[(2,3)],"group_balanced":balanced,"model_optimal":[(2,3)]}
        self.assertEqual(sum(map(covered,feasible)),57)
        self.assertEqual(sum(map(covered,balanced)),37)
        self.assertEqual([z for z in feasible if covered(z)==5],[(2,3)])
        self.assertEqual(min(map(covered,feasible)),3)
        rng=Random(71123)
        draws=[feasible[rng.randrange(15)] for _ in range(8)]
        self.assertIn((2,3),draws[:4])
        self.assertNotIn((0,3),draws)
        self.assertIn(draws[4],balanced)
        self.assertNotEqual(draws[4],(2,3))
        pins={role:[] for role in protocols}
        adoption_pins=[[] for _ in range(4)]
        saved_forecasts=[]
        adoption_truth=[]
        reference_predictions=[]
        mixture_weights={"mixture_uniform":(1,1,1),"mixture_emphasis_0":(2,1,1),
            "mixture_emphasis_1":(1,2,1),"mixture_emphasis_2":(1,1,2)}
        denominators={k:sum(w) for k,w in mixture_weights.items()}
        denominators.update({k:1 for k in ("seed_persistence","ndlib_0","ndlib_1","ndlib_2")})
        self.assertEqual({m["model_id"]:m["probability_denominator"]
            for m in propagation_plan["models"]},denominators)
        forecast_dir=root/"private-propagation-forecasts"
        forecast_dir.mkdir(mode=0o700)
        def reference_trace(initial,threshold,graph=edges):
            # Independent test-only simultaneous endpoint arithmetic on
            # the declared six-node fixture; not a production simulator.
            active={j for j,value in enumerate(initial) if value}
            rows=[]
            for _ in range(3):
                added=set()
                for j in range(6):
                    neighbors={k for a,k in graph if a==j}
                    if neighbors and Fraction(len(neighbors&active),len(neighbors))>=threshold:
                        added.add(j)
                active|=added
                rows.append([int(j in active) for j in range(6)])
            return rows
        def adoption_cursors():
            return {"assignment":pins["assignment"][:],"receipt":pins["receipt"][:],
                "adoption":deepcopy(adoption_pins)}
        def observe_step(i,step,values):
            f=adoption_protocols[step]
            raw=packet(f,"behavior",f"t{i}",values)
            day=9+4*i
            operations=[request(f"adopt-{i}","submit",at(day,3.5+6*step),raw),
                request(f"close-{i}","advance",at(day,4+6*step))]
            if live_adoption_calls:
                saved=[live_adoption_calls[step]("submit",{"request":q})["receipt"] for q in operations]
            else:
                _,saved=stream(adoption_sources[step],*operations)
            adoption_pins[step].append(cursor(saved[-1]))
            return raw,saved[-1]
        actual=[]
        for i,z in enumerate(draws):
            graph_edges={1:edges|{(3,2)},2:edges-{(2,3)},4:edges-{(0,1)}}.get(i,edges)
            unknown=[(2,3)] if i in (3,6) else []
            raw=packet(graph_protocol,"relation",f"t{i}",relation_rows(graph_edges,n=6,unknown=unknown))
            _,closed=stream(graph_source,request(f"graph-{i}","submit",at(7+4*i,5),raw),
                request(f"graph-close-{i}","advance",at(7+4*i,6)))
            graph_pins.append(cursor(closed[-1]))
            snapshots=topology.capture_rolling_topology(path,graph_plan,**graph_options,
                cursors=graph_pins,assignment_prefix=pins["assignment"][:])
            self.assertEqual(snapshots[:-1],saved_graphs)
            snapshot=snapshots[-1]
            saved_graphs.append(snapshot)
            if i in (3,6):
                self.assertEqual(snapshot["status"],"INCOMPLETE_TOPOLOGY")
                self.assertEqual(snapshot["known_dyads"],29)
                self.assertIsNone(snapshot["dataset"])
                self.assertIsNone(snapshot["adjacent_edge_additions"])
            else:
                self.assertEqual(snapshot["status"],"COMPLETE")
                self.assertEqual(snapshot["known_dyads"],30)
                self.assertEqual(snapshot["dataset"]["edges"],
                    sorted([[spec["actors"][b],spec["actors"][a]] for a,b in graph_edges]))
                self.assertEqual((snapshot["adjacent_edge_additions"],snapshot["adjacent_edge_removals"]),
                    (None,None) if i in (0,4,7) else (1,0) if i in (1,5) else (0,2) if i==2 else (0,0))
            last_graph_packet,last_graph_receipt=raw,closed[-1]
            assigned=[int(j in z) for j in range(6)]
            uptake=assigned[:]
            if i==1:
                uptake[z[0]]=0
                uptake[next(j for j in range(6) if j not in z)]=1
            y=[b+uptake[j]+2*int(any(uptake[k] and (j,k) in edges for k in range(6)))
                for j,b in enumerate(behavior)]
            if i==4:
                y[0]=None
            for offset,(role,values) in enumerate(zip(("assignment","receipt","outcome"),(assigned,uptake,y))):
                day=8+4*i+offset
                raw=packet(protocols[role],"behavior",f"t{i}",values)
                _,saved=stream(sources[role],request(f"measure-{i}","submit",at(day,1),raw),
                    request(f"close-{i}","advance",at(day,2)))
                pins[role].append(cursor(saved[-1]))
                if i==0 and role=="assignment":
                    with self.assertRaisesRegex(ValueError,"empty source"):
                        topology.capture_rolling_topology(path,graph_plan,**graph_options,
                            cursors=graph_pins,assignment_prefix=[])
                if role=="receipt":
                    initial=uptake[:]
                    if i==6:
                        initial[initial.index(1)]=0
                        initial[next(j for j,v in enumerate(uptake) if v==0)]=1
                    measured=initial[:]
                    if i==7:
                        measured[0]=None
                    observe_step(i,0,measured)
                    reference={"seed_persistence":[initial[:] for _ in range(3)],
                        **{f"ndlib_{j}":reference_trace(initial,Fraction(th))
                            for j,th in enumerate((.25,.5,1.0))}}
                    for key,weights in mixture_weights.items():
                        reference[key]=[[sum(weights[k] for k in range(3)
                            if reference[f"ndlib_{k}"][step][actor])
                            for actor in range(6)] for step in range(3)]
                    reference_predictions.append(reference)
                    issue_pins=adoption_cursors()
                    if i in (6,7):
                        with self.assertRaisesRegex(ValueError,"initial state not eligible"):
                            propagation.issue_propagation_forecast(path,propagation_plan,
                                **propagation_options,cursors=issue_pins)
                        saved_forecasts.append(None)
                    else:
                        forecast=propagation.issue_propagation_forecast(path,propagation_plan,
                            **propagation_options,cursors=issue_pins)
                        self.assertEqual(forecast["models"],reference)
                        target=forecast_dir/f"{i}.json"
                        target.write_text(json.dumps(forecast,sort_keys=True),encoding="utf-8")
                        saved_forecasts.append(json.loads(target.read_text(encoding="utf-8")))
                    if i>=4:
                        if i in (6,7):
                            with self.assertRaisesRegex(ValueError,
                                    "INCOMPLETE_TOPOLOGY" if i==6 else "INCOMPLETE_INITIAL_OR_UPTAKE"):
                                topology.issue_rolling_propagation_forecast(path,graph_plan,prop_cal,
                                    saved_forecasts[:4],**graph_options,cursors=issue_pins,snapshots=saved_graphs)
                            rolling_forecasts.append(None)
                            rolling_reference.append(None)
                        else:
                            pair=topology.issue_rolling_propagation_forecast(path,graph_plan,prop_cal,
                                saved_forecasts[:4],**graph_options,cursors=issue_pins,snapshots=saved_graphs)
                            traces=[reference_trace(initial,Fraction(th),graph_edges) for th in (.25,.5,1.0)]
                            expected_current=[[traces[0][step][j]+traces[1][step][j]+2*traces[2][step][j]
                                for j in range(6)] for step in range(3)]
                            expected_pair={"seed_persistence":reference["seed_persistence"],
                                "fixed_topology":reference["mixture_emphasis_2"],"current_topology":expected_current}
                            self.assertEqual(pair["models"],expected_pair)
                            self.assertEqual(pair["topology_snapshot_hash"],snapshot["snapshot_hash"])
                            self.assertEqual(pair["calibration_hash"],prop_cal["calibration_hash"])
                            target=forecast_dir/f"rolling-{i}.json"
                            target.write_text(json.dumps(pair,sort_keys=True),encoding="utf-8")
                            rolling_forecasts.append(json.loads(target.read_text(encoding="utf-8")))
                            rolling_reference.append(expected_pair)
                    if i in (4,5):
                        start_live_sources()
                        if i==4:
                            live=topology.RollingPropagationConsumer(path,graph_plan,prop_cal,
                                saved_forecasts[:4],**graph_options,addresses=live_addresses,monitor_plan=rolling_monitor)
                        issued=live.refresh(cursors=issue_pins,snapshots=saved_graphs)
                        self.assertEqual(issued["trials"][-1]["status"],"ISSUED")
                        self.assertEqual(issued["trials"][-1]["forecast_hash"],rolling_forecasts[-1]["forecast_hash"])
                        self.assertFalse(issued["trials"][-1]["scored"])
                        with (patch.object(topology,"_make_pair",side_effect=AssertionError("stable reissue")),
                                patch.object(topology,"_score_pairs",side_effect=AssertionError("premature scoring")),
                                patch.object(propagation,"_verified_forecasts",side_effect=AssertionError("stable refit"))):
                            self.assertEqual(live.refresh(cursors=issue_pins,snapshots=saved_graphs),issued)
                        if i==5:
                            late_issued=late_live.refresh(cursors=issue_pins,snapshots=saved_graphs)
                            self.assertEqual(late_issued["trials"][-1]["status"],"ISSUED")
                    # Test-only heterogeneous global threshold schedule, fixed
                    # before collection. Independent held-out trial targets
                    # use .5 rather than selecting another validation model.
                    truth_key=("ndlib_0","ndlib_2","ndlib_1","ndlib_0")[i] if i<4 else "ndlib_1"
                    targets=deepcopy(reference[truth_key])
                    if i==7:
                        targets[1][0]=None
                    if i==5:
                        targets[2][0]=1-targets[2][0]
                    adoption_truth.append(targets)
                    for step,values in enumerate(targets,1):
                        last_adoption_packet,last_adoption_receipt=observe_step(i,step,values)
                        if i==0 and step==1:
                            with self.assertRaisesRegex(ValueError,"actual source head|empty source"):
                                propagation.issue_propagation_forecast(path,propagation_plan,
                                    **propagation_options,cursors=issue_pins)
                        if i in (4,5):
                            with patch.object(topology,"_make_pair",side_effect=AssertionError("target reissue")):
                                live_report=live.refresh(cursors=adoption_cursors(),snapshots=saved_graphs)
                            self.assertEqual(live_report["trials"][-1]["scored"],step==3)
                            if i==4 and step==1:
                                late_live=topology.RollingPropagationConsumer(path,graph_plan,prop_cal,
                                    saved_forecasts[:4],**graph_options,addresses=live_addresses,monitor_plan=rolling_monitor)
                            with patch.object(topology,"_make_pair",side_effect=AssertionError("late reissue")):
                                late_report=late_live.refresh(cursors=adoption_cursors(),snapshots=saved_graphs)
                            self.assertEqual(late_report["trials"][0]["status"],"MISSED_OR_INELIGIBLE")
                    if i in (4,5):
                        with (patch.object(topology,"_make_pair",side_effect=AssertionError("stable reissue")),
                                patch.object(topology,"_score_pairs",side_effect=AssertionError("stable rescore"))):
                            self.assertEqual(live.refresh(cursors=adoption_cursors(),snapshots=saved_graphs),live_report)
                        stop_live_sources()
                        if i==4:
                            with self.assertRaisesRegex(ValueError,"actual source head"):
                                topology.issue_rolling_propagation_forecast(path,graph_plan,prop_cal,
                                    saved_forecasts[:4],**graph_options,cursors=issue_pins,snapshots=saved_graphs)
                if role=="outcome":
                    last_packet,last_receipt=raw,saved[-1]
            actual.append((z,y))
            if i==3:
                first_pins=deepcopy(pins)
                first=policy.evaluate_network_policies(path,plan,sources=sources,cursors=pins)
                early_sensitivity=policy.evaluate_network_policy_sensitivity(path,sensitivity_plan,
                    sources=sources,cursors=pins)
                first_adoption_pins=adoption_cursors()
                early_propagation=propagation.evaluate_propagation_forecasts(path,propagation_plan,
                    **propagation_options,cursors=first_adoption_pins,forecasts=saved_forecasts[:])
                prop_cal=propagation.calibrate_propagation_forecasts(path,propagation_plan,
                    **propagation_options,cursors=first_adoption_pins,forecasts=saved_forecasts[:])
                calibration_file=forecast_dir/"calibration.json"
                calibration_file.write_text(json.dumps(prop_cal,sort_keys=True),encoding="utf-8")
                prop_cal=json.loads(calibration_file.read_text(encoding="utf-8"))
                self.assertEqual(prop_cal["selection_status"],"SELECTED")
                self.assertEqual(prop_cal["selected_model_id"],"mixture_emphasis_2")
                self.assertEqual(prop_cal["selected_model"]["threshold_weights"],[1,1,2])
                self.assertEqual(prop_cal["scores"]["mixture_emphasis_2"]["pooled"]["squared_loss_sum"],
                    {"numerator":103,"denominator":16})
                self.assertEqual(prop_cal["scores"],early_propagation["scores"])
                missing_cal_forecasts=saved_forecasts[:]
                missing_cal_forecasts[2]=None
                missing_cal=propagation.calibrate_propagation_forecasts(path,propagation_plan,
                    **propagation_options,cursors=first_adoption_pins,forecasts=missing_cal_forecasts)
                self.assertEqual(missing_cal["selection_status"],"INCOMPLETE_CALIBRATION")
                self.assertIsNone(missing_cal["selected_model_id"])
            if i==5:
                validation_pins=adoption_cursors()
                validation_forecasts=saved_forecasts[:]
                rolling_complete=topology.validate_rolling_propagation(path,graph_plan,prop_cal,saved_forecasts[:4],
                    **graph_options,cursors=validation_pins,snapshots=saved_graphs,forecasts=rolling_forecasts)
                self.assertEqual(rolling_complete["validation_status"],"SYNTHETIC_TOPOLOGY_IMPROVEMENT")
                self.assertEqual(rolling_complete["paired_brier_gain"]["fixed_topology"]["pooled"]
                    ["complete_planned_brier_gain"],{"numerator":5,"denominator":144})
                self.assertEqual(rolling_complete["scores"]["fixed_topology"]["pooled"]["squared_loss_sum"],
                    {"numerator":4,"denominator":1})
                self.assertEqual(rolling_complete["scores"]["current_topology"]["pooled"]["squared_loss_sum"],
                    {"numerator":11,"denominator":4})
                self.assertEqual(rolling_complete["scores"]["seed_persistence"]["pooled"]["squared_loss_sum"],
                    {"numerator":16,"denominator":1})
                rolling_missing=topology.validate_rolling_propagation(path,graph_plan,prop_cal,saved_forecasts[:4],
                    **graph_options,cursors=validation_pins,snapshots=saved_graphs,
                    forecasts=[rolling_forecasts[0],None])
                self.assertEqual(live_report["registered_looks"],[rolling_complete])
                monitor_reference=live_report["monitoring"]
                self.assertEqual(monitor_reference["status"],"WARMUP")
                self.assertEqual(monitor_reference["reference"]["complete_trial_count"],2)
                self.assertEqual(monitor_reference["reference"]["mean_complete_trial_brier"]["current_topology"],
                    {"numerator":11,"denominator":144})
                self.assertEqual(monitor_reference["reference"]["current_vs_fixed_mean_brier_gain"],
                    {"numerator":5,"denominator":144})
                self.assertEqual(late_report["monitoring"]["reference"]["complete_trial_count"],1)
                self.assertIsNone(late_report["monitoring"]["reference"]["mean_complete_trial_brier"]["current_topology"])
                self.assertEqual(late_report["registered_looks"][0]["validation_status"],"INCOMPLETE_VALIDATION")
                self.assertEqual({v["pooled"]["scored_cells"] for v in
                    late_report["registered_looks"][0]["scores"].values()},{18})
                self.assertEqual(rolling_missing["validation_status"],"INCOMPLETE_VALIDATION")
                self.assertEqual({v["pooled"]["scored_cells"] for v in rolling_missing["scores"].values()},{18})
                self.assertIsNone(rolling_missing["paired_brier_gain"]["fixed_topology"]["pooled"]
                    ["complete_planned_brier_gain"])
                validation=propagation.validate_propagation_calibration(path,propagation_plan,prop_cal,
                    **propagation_options,cursors=validation_pins,forecasts=validation_forecasts)
                self.assertEqual(validation["validation_status"],"SYNTHETIC_HELD_OUT_IMPROVEMENT")
                self.assertEqual(validation["validation_trial_count"],2)
                self.assertEqual(validation["paired_brier_gain"]["pooled"]["complete_planned_brier_gain"],
                    {"numerator":1,"denominator":3})
                incomplete=validation_forecasts[:]
                incomplete[2]=None
                no_selection=propagation.validate_propagation_calibration(path,propagation_plan,missing_cal,
                    **propagation_options,cursors=validation_pins,forecasts=incomplete)
                self.assertEqual(no_selection["validation_status"],"NO_CALIBRATION_SELECTION")
                self.assertIsNone(no_selection["paired_brier_gain"])
                incomplete=validation_forecasts[:]
                incomplete[5]=None
                missing_validation=propagation.validate_propagation_calibration(path,propagation_plan,prop_cal,
                    **propagation_options,cursors=validation_pins,forecasts=incomplete)
                self.assertEqual(missing_validation["validation_status"],"INCOMPLETE_VALIDATION")
                self.assertIsNone(missing_validation["paired_brier_gain"]["pooled"]["complete_planned_brier_gain"])
                with self.assertRaisesRegex(ValueError,"actual source head"):
                    propagation.calibrate_propagation_forecasts(path,propagation_plan,
                        **propagation_options,cursors=first_adoption_pins,forecasts=saved_forecasts[:4])
        rolling_pins=adoption_cursors()
        rolling_final=topology.validate_rolling_propagation(path,graph_plan,prop_cal,saved_forecasts[:4],
            **graph_options,cursors=rolling_pins,snapshots=saved_graphs,forecasts=rolling_forecasts)
        start_live_sources()
        with patch.object(topology,"_make_pair",side_effect=AssertionError("historical reissue")):
            live_final=live.refresh(cursors=rolling_pins,snapshots=saved_graphs)
        self.assertEqual(live_final["registered_looks"],[rolling_complete,rolling_final])
        self.assertEqual(live_final["matured_validation_trial_count"],4)
        monitor_final=live_final["monitoring"]
        self.assertEqual(monitor_final["status"],"OBSERVATION_REVIEW")
        self.assertEqual(monitor_final["reference"],monitor_reference["reference"])
        comparison=monitor_final["comparisons"][0]
        self.assertEqual(comparison["rolling"]["planned_cells"],36)
        self.assertEqual(comparison["rolling"]["scored_cells"],0)
        self.assertEqual(comparison["signals"]["coverage"]["score_coverage"]["status"],"THRESHOLD_CROSSED")
        self.assertEqual(comparison["signals"]["coverage"]["issuance_coverage"]["status"],"THRESHOLD_CROSSED")
        self.assertEqual(comparison["signals"]["brier_increase"]["current_topology"]["status"],"NOT_ESTIMABLE")
        self.assertEqual(comparison["signals"]["calibration_gap_increase"]["status"],"NOT_ESTIMABLE")
        self.assertEqual(comparison["signals"]["relative_gain_drop"]["status"],"NOT_ESTIMABLE")
        with (patch.object(topology,"_make_pair",side_effect=AssertionError("monitor reissue")),
                patch.object(topology,"_score_pairs",side_effect=AssertionError("monitor rescore")),
                patch.object(topology,"_monitor_window",side_effect=AssertionError("monitor recompute")),
                patch.object(topology,"_compare_monitor_windows",side_effect=AssertionError("monitor recompare"))):
            self.assertEqual(live.refresh(cursors=rolling_pins,snapshots=saved_graphs),live_final)
        stop_live_sources()
        self.assertEqual(rolling_final["validation_status"],"INCOMPLETE_VALIDATION")
        self.assertEqual([r["input_status"] for r in rolling_final["trial_bindings"]],
            ["ELIGIBLE","ELIGIBLE","INCOMPLETE_TOPOLOGY","INCOMPLETE_INITIAL_OR_UPTAKE"])
        self.assertEqual({v["pooled"]["scored_cells"] for v in rolling_final["scores"].values()},{36})
        self.assertEqual({v["pooled"]["planned_cells"] for v in rolling_final["scores"].values()},{72})
        self.assertIsNone(rolling_final["paired_brier_gain"]["fixed_topology"]["pooled"]
            ["complete_planned_brier_gain"])
        changed_pair=deepcopy(rolling_forecasts)
        changed_pair[0]["models"]["current_topology"][0][0]^=1
        changed_pair[0]["forecast_hash"]=_digest({k:v for k,v in changed_pair[0].items() if k!="forecast_hash"})
        with self.assertRaisesRegex(ValueError,"rolling forecast does not replay exactly"):
            topology.validate_rolling_propagation(path,graph_plan,prop_cal,saved_forecasts[:4],
                **graph_options,cursors=rolling_pins,snapshots=saved_graphs,forecasts=changed_pair)
        changed_graph=deepcopy(saved_graphs)
        changed_graph[4]["dataset_hash"]="sha256:"+"0"*64
        changed_graph[4]["snapshot_hash"]=_digest({k:v for k,v in changed_graph[4].items() if k!="snapshot_hash"})
        with self.assertRaisesRegex(ValueError,"topology snapshots do not replay exactly"):
            topology.validate_rolling_propagation(path,graph_plan,prop_cal,saved_forecasts[:4],
                **graph_options,cursors=rolling_pins,snapshots=changed_graph,forecasts=rolling_forecasts)
        self.assertEqual(rolling_complete,topology.validate_rolling_propagation(path,graph_plan,prop_cal,
            saved_forecasts[:4],**graph_options,cursors=validation_pins,
            snapshots=saved_graphs[:6],forecasts=rolling_forecasts[:2]))
        graph_assignment_prefix=pins["assignment"][:-1]
        self.assertEqual(saved_graphs,topology.replay_rolling_topology(path,graph_plan,**graph_options,
            cursors=graph_pins,assignment_prefix=graph_assignment_prefix))
        with self.assertRaisesRegex(ValueError,"before any source collection"):
            topology.freeze_rolling_topology_plan(path,propagation_plan,
                **graph_options,topology_protocol=graph_protocol)
        wrong_graph_pins=deepcopy(graph_pins)
        wrong_graph_pins[-1]["checkpoint_hash"]="sha256:"+"0"*64
        with self.assertRaisesRegex(ValueError,"exact replayed commit"):
            topology.replay_rolling_topology(path,graph_plan,**graph_options,
                cursors=wrong_graph_pins,assignment_prefix=graph_assignment_prefix)
        previous=next(x["active_packet_hash"] for x in last_graph_receipt["slots"]
            if x["wave_id"]=="t7" and x["stream"]=="relation")
        revised_graph={**last_graph_packet,"source_revision":"graph-corrected",
            "measurements":relation_rows(edges|{(3,2)},n=6)}
        _,[revised_receipt]=stream(graph_source,request("graph-revise","revise",at(39),revised_graph,
            predecessor=previous,review="synthetic-review:correction"))
        self.assertEqual(saved_graphs,topology.replay_rolling_topology(path,graph_plan,**graph_options,
            cursors=graph_pins,assignment_prefix=graph_assignment_prefix))
        self.assertEqual(rolling_final,topology.validate_rolling_propagation(path,graph_plan,prop_cal,
            saved_forecasts[:4],**graph_options,cursors=rolling_pins,
            snapshots=saved_graphs,forecasts=rolling_forecasts))
        previous=next(x["active_packet_hash"] for x in revised_receipt["slots"]
            if x["wave_id"]=="t7" and x["stream"]=="relation")
        withdrawn_graph={**revised_graph,"source_revision":"graph-withdrawn",
            "actor_status":["WITHDRAWN"]+["PRESENT"]*5,
            "measurements":relation_rows(edges|{(3,2)},n=6,
                unknown=[(a,b) for a in range(6) for b in range(6) if a!=b and (a==0 or b==0)])}
        stream(graph_source,request("graph-withdraw","revise",at(40),withdrawn_graph,
            predecessor=previous,review="synthetic-review:withdrawal"))
        with self.assertRaisesRegex(ValueError,"withdrawal requires governance review"):
            topology.replay_rolling_topology(path,graph_plan,**graph_options,
                cursors=graph_pins[:1],assignment_prefix=[])
        with self.assertRaisesRegex(ValueError,"withdrawal requires governance review"):
            topology.validate_rolling_propagation(path,graph_plan,prop_cal,saved_forecasts[:4],
                **graph_options,cursors=validation_pins,snapshots=saved_graphs[:6],forecasts=rolling_forecasts[:2])
        start_live_sources()
        with self.assertRaisesRegex(ValueError,"withdrawal requires governance review"):
            live.refresh(cursors=rolling_pins,snapshots=saved_graphs)
        self.assertFalse(live._forecasts)
        self.assertFalse(live._scores)
        self.assertFalse(live._looks)
        self.assertFalse(live._monitor_cache)
        stop_live_sources()
        print("NETWORK_PROPAGATION_ROLLING_LIVE_JSON="+json.dumps({
            "complete":live_report,"final":live_final,"missed":late_report,
            "offline_report_parity":True,"unchanged_refresh_no_reissue_or_rescore":True,
            "withdrawal_cleared_live_state":True},sort_keys=True),flush=True)
        print("NETWORK_PROPAGATION_TOPOLOGY_JSON="+json.dumps({
            "plan_hash":graph_plan["plan_hash"],"snapshots":[{k:v for k,v in g.items() if k!="dataset"}
                for g in saved_graphs],"late_capture_rejected":True,"revision_preserved_pins":True,
            "withdrawal_blocked":True,"dynamic_forecast_executed":True},sort_keys=True),flush=True)
        propagation_pins=adoption_cursors()
        propagation_report=propagation.evaluate_propagation_forecasts(path,propagation_plan,
            **propagation_options,cursors=propagation_pins,forecasts=saved_forecasts)
        final_validation=propagation.validate_propagation_calibration(path,propagation_plan,prop_cal,
            **propagation_options,cursors=propagation_pins,forecasts=saved_forecasts)
        self.assertEqual(final_validation["validation_status"],"INCOMPLETE_VALIDATION")
        self.assertEqual(final_validation["selected_model_id"],"mixture_emphasis_2")
        self.assertEqual(final_validation["calibration_hash"],prop_cal["calibration_hash"])
        self.assertEqual(final_validation["validation_trial_count"],4)
        self.assertEqual(final_validation["paired_brier_gain"]["pooled"]["scored_cells"],36)
        self.assertFalse(final_validation["model_reselected"])
        self.assertFalse(final_validation["empirical_forecast_qualified"])
        self.assertEqual(validation,propagation.validate_propagation_calibration(path,propagation_plan,prop_cal,
            **propagation_options,cursors=validation_pins,forecasts=validation_forecasts))
        altered=deepcopy(prop_cal)
        altered["selected_model_id"]="ndlib_0"
        altered["calibration_hash"]=_digest({k:v for k,v in altered.items() if k!="calibration_hash"})
        with self.assertRaisesRegex(ValueError,"calibration artifact does not replay exactly"):
            propagation.validate_propagation_calibration(path,propagation_plan,altered,
                **propagation_options,cursors=propagation_pins,forecasts=saved_forecasts)
        with self.assertRaisesRegex(ValueError,"later registered trial look"):
            propagation.validate_propagation_calibration(path,propagation_plan,prop_cal,
                **propagation_options,cursors=first_adoption_pins,forecasts=saved_forecasts[:4])
        report=policy.evaluate_network_policies(path,plan,sources=sources,cursors=pins)
        robust=policy.evaluate_network_policy_sensitivity(path,sensitivity_plan,sources=sources,cursors=pins)
        blocked=policy.evaluate_network_policies(path,unsupported,sources=sources,cursors=pins)
        self.assertEqual(first["model_conditional"],report["model_conditional"])
        self.assertEqual(first,policy.evaluate_network_policies(path,plan,sources=sources,cursors=first_pins))
        self.assertEqual(report["feasible_allocation_count"],15)
        def ratio(x):
            return {"numerator":x.numerator,"denominator":x.denominator}
        # Independent full-response arithmetic for every policy/condition.
        for name,d,s in (("null",0,0),("direct_only",1,0),("spillover_only",0,2),
                ("joint",1,2),("adverse_spillover",1,-2)):
            means={k:sum((Fraction(sum(behavior)+2*d+s*covered(z),6) for z in zs),
                Fraction(0))/len(zs) for k,zs in supports.items()}
            best=max(Fraction(sum(behavior)+2*d+s*covered(z),6) for z in feasible)
            result=report["model_conditional"][name]
            self.assertEqual(result["oracle_value"],ratio(best))
            for k,expected in means.items():
                row=result["policies"][k]
                self.assertEqual(row,{"value":ratio(expected),
                    "difference_from_uniform":ratio(expected-means["uniform"]),
                    "model_optimality_gap":ratio(best-expected)})
        self.assertEqual(report["model_conditional"]["joint"]["policies"]["model_optimal"]["model_optimality_gap"],
            ratio(Fraction(0)))
        self.assertEqual(report["model_conditional"]["adverse_spillover"]["policies"]["model_optimal"]["model_optimality_gap"],
            ratio(Fraction(2,3)))
        for n,result in ((4,first),(8,report)):
            rows=result["recorded_assignment_policy"]
            for k,zs in supports.items():
                w=[Fraction(15,len(zs)) if z in zs else Fraction(0) for z,y in actual[:n]]
                hits=sum(x>0 for x in w)
                info=rows[k]["weights"]
                self.assertEqual(info["positive_weight_trials"],hits)
                self.assertEqual(info["zero_weight_trials"],n-hits)
                self.assertEqual(info["effective_sample_size"],
                    ratio(sum(w)**2/sum(x*x for x in w)) if hits else None)
                # Signed paired weights are applied to the same missing
                # outcome, not separately bounded policy means.
                for field,weights in (("policy_value",w),
                        ("difference_from_uniform",[x-1 for x in w])):
                    lower=[]
                    upper=[]
                    complete=True
                    for (_,y),weight in zip(actual[:n],weights):
                        a=weight*Fraction(sum(0 if v is None else v for v in y),6)
                        b=weight*Fraction(sum(10 if v is None else v for v in y),6)
                        lower.append(min(a,b))
                        upper.append(max(a,b))
                        if weight and any(v is None for v in y):
                            complete=False
                    observed=rows[k][field]
                    self.assertEqual(observed["realized_estimator_range"],
                        {"lower":ratio(sum(lower)/n),"upper":ratio(sum(upper)/n)})
                    if complete and hits:
                        self.assertEqual(observed["estimate"],ratio(sum(lower)/n))
                        self.assertAlmostEqual(observed["sample_standard_error"],(float(variance(lower))/n)**.5)
                    else:
                        self.assertIsNone(observed["estimate"])
                        self.assertIsNone(observed["sample_standard_error"])
                        self.assertEqual(observed["status"],"NOT_ESTIMABLE")
        self.assertEqual(report["recorded_assignment_policy"]["incoming_degree"]["policy_value"]["reason"],
            "no_observed_positive_policy_weight")
        self.assertEqual(report["recorded_assignment_policy"]["model_optimal"]["policy_value"]["status"],
            "ESTIMABLE_IN_DECLARED_DESIGN")
        self.assertEqual(report["recorded_assignment_policy"]["model_optimal"]["difference_from_uniform"]["status"],
            "NOT_ESTIMABLE")
        self.assertEqual(report["recorded_assignment_policy"]["uniform"]["difference_from_uniform"]["estimate"],
            ratio(Fraction(0)))
        self.assertTrue(all(not row["full_logging_support"] and row["policy_value"]["reason"]==
            "policy_allocation_outside_logging_support" and row["policy_value"]["realized_estimator_range"] is None
            for row in blocked["recorded_assignment_policy"].values()))
        self.assertIsNotNone(blocked["model_conditional"]["joint"]["policies"]["model_optimal"]["value"])
        self.assertFalse(report["empirical_causal_effect_identified"])
        # The uncertainty set and all logging laws were registered before
        # any outcomes. Independent tuple arithmetic for each scenario.
        scenario_values={}
        for c in scenarios:
            values={}
            for z in feasible:
                score=0
                for i,b in enumerate(behavior):
                    count=sum((i,j) in edges for j in z)
                    exposed=int(count>0) if c["exposure"]=="ANY_OUTGOING" else count
                    score+=b+c["group_direct"][i//3]*int(i in z)+c["group_spillover"][i//3]*exposed
                values[z]=Fraction(score,6)
            scenario_values[c["scenario_id"]]=values
        best={k:max(v.values()) for k,v in scenario_values.items()}
        winner=min(feasible,key=lambda z:(max(best[k]-v[z] for k,v in scenario_values.items()),
            -min(v[z] for v in scenario_values.values()),z))
        self.assertEqual(winner,(0,4))
        self.assertEqual(sensitivity_plan["robust_support_hash"],_digest([17]))
        all_supports={**supports,"minimax_regret":[winner]}
        for k,zs in all_supports.items():
            means={name:sum(v[z] for z in zs)/len(zs) for name,v in scenario_values.items()}
            row=robust["robustness"][k]
            self.assertEqual(row["worst_value"],ratio(min(means.values())))
            self.assertEqual(row["maximum_regret"],ratio(max(best[name]-m for name,m in means.items())))
            for name,m in means.items():
                self.assertEqual(robust["scenario_results"][name]["policies"][k]["value"],ratio(m))
        self.assertEqual(robust["robustness"]["minimax_regret"]["maximum_regret"],ratio(Fraction(1)))
        self.assertEqual(robust["robustness"]["model_optimal"]["maximum_regret"],ratio(Fraction(7,6)))
        self.assertEqual(early_sensitivity["scenario_results"],robust["scenario_results"])
        self.assertEqual(early_sensitivity["logging_precision"],robust["logging_precision"])
        self.assertEqual(early_sensitivity,policy.evaluate_network_policy_sensitivity(path,sensitivity_plan,
            sources=sources,cursors=first_pins))
        # Compute independent exact logging-distribution moments, never
        # fit variance or design support from the eight observed outcomes.
        for name,values in scenario_values.items():
            for design in ("uniform","half_uniform_half_balanced","balanced_only"):
                probabilities={z:(Fraction(1,15) if design=="uniform" else
                    (Fraction(1,30)+Fraction(int(z in balanced),18) if design=="half_uniform_half_balanced"
                    else Fraction(int(z in balanced),9))) for z in feasible}
                for k,zs in all_supports.items():
                    row=robust["logging_precision"][name][design][k]
                    mass=sum(probabilities[z] for z in zs)
                    self.assertEqual(row["positive_weight_probability"],ratio(mass))
                    self.assertEqual(row["no_positive_weight_probability"],
                        {str(n):ratio((1-mass)**n) for n in (8,16)})
                    if any(probabilities[z]==0 for z in zs):
                        self.assertEqual(row["status"],"NOT_ESTIMABLE")
                        self.assertIsNone(row["exact_expectation"])
                        self.assertIsNone(row["exact_single_draw_variance"])
                        continue
                    mean=sum(values[z] for z in zs)/len(zs)
                    spread=Fraction(0)
                    second=Fraction(0)
                    for z,prob in probabilities.items():
                        if not prob:
                            continue
                        weight=Fraction(1,len(zs))/prob if z in zs else Fraction(0)
                        second+=prob*weight**2
                        spread+=prob*(weight*values[z]-mean)**2
                    self.assertEqual(row["exact_expectation"],ratio(mean))
                    self.assertEqual(row["exact_single_draw_variance"],ratio(spread))
                    self.assertEqual(row["asymptotic_ess_fraction"],ratio(1/second))
                    self.assertEqual(row["exact_mean_variance_by_trial_count"],
                        {str(n):ratio(spread/n) for n in (8,16)})
        for k in supports:
            self.assertEqual(robust["recorded_assignment_policy"][k],report["recorded_assignment_policy"][k])
        observed=robust["recorded_assignment_policy"]["minimax_regret"]
        weights=[Fraction(15) if z==winner else Fraction(0) for z,y in actual]
        self.assertEqual(observed["weights"]["positive_weight_trials"],sum(w>0 for w in weights))
        for field,ws in (("policy_value",weights),("difference_from_uniform",[w-1 for w in weights])):
            lower=[]
            upper=[]
            known=True
            for (_,y),w in zip(actual,ws):
                a=w*Fraction(sum(0 if v is None else v for v in y),6)
                b=w*Fraction(sum(10 if v is None else v for v in y),6)
                lower.append(min(a,b))
                upper.append(max(a,b))
                known=known and (w==0 or all(v is not None for v in y))
            row=observed[field]
            self.assertEqual(row["realized_estimator_range"],{"lower":ratio(sum(lower)/8),
                "upper":ratio(sum(upper)/8)})
            if known and any(weights):
                self.assertEqual(row["estimate"],ratio(sum(lower)/8))
                self.assertAlmostEqual(row["sample_standard_error"],(float(variance(lower))/8)**.5)
            else:
                self.assertIsNone(row["estimate"])
        self.assertFalse(robust["logging_designs_executed"])
        self.assertFalse(robust["empirical_response_heterogeneity_established"])
        # Actual original NDlib engine, with fixed hand-derived trajectories
        # on the two triangles and explicitly reversed single bridge D -> C.
        from sociolab import network_policy_diffusion as dp
        import numpy as np
        rng_state=np.random.get_state()
        diffusion=dp.evaluate_network_policy_diffusion(path,diffusion_plan)
        after=np.random.get_state()
        self.assertEqual(rng_state[0],after[0])
        np.testing.assert_array_equal(rng_state[1],after[1])
        self.assertEqual(rng_state[2:],after[2:])
        self.assertEqual(diffusion["actual_engine_cases"],45)
        self.assertEqual(diffusion["engine_version"],"6.0.1")
        self.assertFalse(diffusion["outcome_records_used"])
        for scenario in diffusion["scenarios"]:
            threshold=scenario["threshold"]
            expected={}
            for z in feasible:
                left=z[1]<3
                right=z[0]>=3
                if threshold==.25:
                    trace=([2,3,3,3] if left else
                        ([2,4,6,6] if 3 in z else [2,3,4,6]) if right else [2,6,6,6])
                elif threshold==.5:
                    trace=([2,3,3,3] if left or right else
                        [2,6,6,6] if 2 in z or 3 in z else [2,5,6,6])
                else:
                    trace=([2,2,2,2] if z==(0,1) or not (left or right) else [2,3,3,3])
                expected[z]=trace
            actual_traces={r["allocation_hash"]:r["adopted_counts"] for r in scenario["allocation_count_traces"]}
            self.assertEqual(actual_traces,{_digest(sum(1<<j for j in z)):v for z,v in expected.items()})
            oracle=max(v[-1] for v in expected.values())
            winner=min(z for z,v in expected.items() if v[-1]==oracle)
            for k,zs in {**all_supports,"threshold_oracle":[winner]}.items():
                row=scenario["policies"][k]
                trajectory=[sum((Fraction(expected[z][j],6) for z in zs),Fraction(0))/len(zs)
                    for j in range(4)]
                self.assertEqual(row["adopted_fraction_by_step"],[ratio(v) for v in trajectory])
                self.assertEqual(row["value"],ratio(trajectory[-1]))
                self.assertEqual(row["model_optimality_gap"],ratio(Fraction(oracle,6)-trajectory[-1]))
        self.assertEqual(diffusion["scenarios"][0]["policies"]["threshold_oracle"]["value"],ratio(Fraction(1)))
        self.assertEqual(diffusion["scenarios"][2]["policies"]["threshold_oracle"]["value"],ratio(Fraction(1,2)))
        with self.assertRaisesRegex(ValueError,"before any source collection"):
            dp.freeze_network_policy_diffusion(path,sensitivity_plan,sources=sources,
                thresholds=[.25,.5,1.0],steps=3,random_seed=81277)
        changed_diffusion=deepcopy(diffusion_plan)
        changed_diffusion["orientation"]="IMPLICIT_DIRECTION"
        changed_diffusion["plan_hash"]=_digest({k:v for k,v in changed_diffusion.items() if k!="plan_hash"})
        with self.assertRaisesRegex(ValueError,"diffusion plan does not replay exactly"):
            dp.evaluate_network_policy_diffusion(path,changed_diffusion)
        changed=deepcopy(sensitivity_plan)
        changed["robust_support_hash"]=_digest([12])
        changed["plan_hash"]=_digest({k:v for k,v in changed.items() if k!="plan_hash"})
        with self.assertRaisesRegex(ValueError,"sensitivity plan does not replay exactly"):
            policy.evaluate_network_policy_sensitivity(path,changed,sources=sources,cursors=pins)
        with self.assertRaisesRegex(ValueError,"before any source collection"):
            policy.freeze_network_policy_sensitivity(path,plan,**sensitivity_options)
        with self.assertRaisesRegex(ValueError,"before any source collection"):
            policy.freeze_network_policy_plan(path,record,**options)
        tampered=deepcopy(plan)
        tampered["conditions"]["joint"]["spillover"]+=1
        tampered["plan_hash"]=_digest({k:v for k,v in tampered.items() if k!="plan_hash"})
        with self.assertRaisesRegex(ValueError,"does not replay exactly"):
            policy.evaluate_network_policies(path,tampered,sources=sources,cursors=pins)
        prior=next(x["active_packet_hash"] for x in last_receipt["slots"]
            if x["wave_id"]=="t7" and x["stream"]=="behavior")
        withdrawn={**last_packet,"source_revision":"outcome-withdrawn",
            "actor_status":["WITHDRAWN"]+last_packet["actor_status"][1:],
            "measurements":[None]+last_packet["measurements"][1:]}
        stream(sources["outcome"],request("withdraw","revise",at(39),withdrawn,
            predecessor=prior,review="synthetic-review:withdrawal"))
        with self.assertRaisesRegex(ValueError,"withdrawal requires governance review"):
            policy.evaluate_network_policies(path,plan,sources=sources,cursors=pins)
        with self.assertRaisesRegex(ValueError,"withdrawal requires governance review"):
            policy.evaluate_network_policy_sensitivity(path,sensitivity_plan,sources=sources,cursors=pins)
        # Compare every rolling pair score and gain to independent per-cell
        # arithmetic, retaining all planned validation cells at both looks.
        for stop,report in ((6,rolling_complete),(8,rolling_final)):
            for steps,location in [([s],s) for s in range(3)]+[(range(3),None)]:
                expected_losses={}
                count=0
                for key in ("seed_persistence","fixed_topology","current_topology"):
                    denominator=1 if key=="seed_persistence" else 4
                    pairs=[(Fraction(rolling_reference[i-4][key][step][j],denominator),y)
                        for i in range(4,stop) if rolling_reference[i-4] is not None
                        for step in steps for j,y in enumerate(adoption_truth[i][step]) if y is not None]
                    count=len(pairs)
                    loss=sum(((p-y)**2 for p,y in pairs),Fraction(0))
                    expected_losses[key]=loss
                    row=report["scores"][key]["pooled"] if location is None else report["scores"][key]["horizons"][location]
                    self.assertEqual(row["squared_loss_sum"],ratio(loss))
                    self.assertEqual(row["scored_cells"],count)
                    for bin_row in row["reliability"]:
                        p=Fraction(bin_row["probability"]["numerator"],bin_row["probability"]["denominator"])
                        ys=[y for q,y in pairs if p==q]
                        self.assertEqual(bin_row["scored_cells"],len(ys))
                        self.assertEqual(bin_row["positive_outcomes"],sum(ys))
                planned=6*(stop-4)*len(steps)
                for key in ("seed_persistence","fixed_topology"):
                    gain=expected_losses[key]-expected_losses["current_topology"]
                    row=report["paired_brier_gain"][key]["pooled"] if location is None else report["paired_brier_gain"][key]["horizons"][location]
                    self.assertEqual(row["known_cell_brier_gain"],ratio(gain/count))
                    self.assertEqual(row["complete_planned_brier_gain"],ratio(gain/planned) if count==planned else None)
                    self.assertEqual(row["planned_gain_completion_range"],
                        {"lower":ratio((gain-planned+count)/planned),"upper":ratio((gain+planned-count)/planned)})
        print("NETWORK_PROPAGATION_ROLLING_JSON="+json.dumps({
            "complete":rolling_complete,"final":rolling_final,"missing":rolling_missing,
            "independent_paired_arithmetic":True,"late_issuance_and_tamper_rejected":True,
            "revision_preserved_pins_and_withdrawal_blocked":True},sort_keys=True),flush=True)
        # Controlled score-only degradation arithmetic. Not another
        # simulated diffusion engine or an observed held-out result.
        from sociolab.dataset import NetworkDataset
        control_dataset=NetworkDataset.from_mapping(saved_graphs[0]["dataset"])
        control_records={"adoption":[[] for _ in range(4)]}
        control_forecasts={}
        control_scores={}
        selected=prop_cal["selected_model"]
        for i in range(8):
            targets=[1,1]+([1]*4 if i<6 else [0]*4)
            for step in range(4):
                control_records["adoption"][step].append((targets[:],{}))
            if i<4:
                continue
            models={"seed_persistence":[[1,1,0,0,0,0]]*3,
                "fixed_topology":[[4,4,2,2,2,2]]*3,
                "current_topology":[[4,4,3,3,3,3]]*3}
            control_forecasts[i]={"models":models,"forecast_hash":_digest(["score-control",i,models])}
            control_scores[i]=topology._score_pairs(control_dataset,propagation_plan,control_records,
                [control_forecasts[i]],i,i+1,selected)
        controlled_monitor=topology._monitor_report(graph_plan,rolling_monitor,selected,control_scores,
            control_forecasts,saved_graphs,8,{})
        self.assertEqual(controlled_monitor["status"],"RECALIBRATION_REVIEW")
        control=controlled_monitor["comparisons"][0]["signals"]
        for name,row in (("Brier",control["brier_increase"]["current_topology"]),
                ("calibration gap",control["calibration_gap_increase"]),
                ("relative gain",control["relative_gain_drop"])):
            self.assertEqual(row["status"],"THRESHOLD_CROSSED",name)
        self.assertEqual(control["brier_increase"]["current_topology"]["delta"],ratio(Fraction(1,3)))
        self.assertEqual(control["calibration_gap_increase"]["delta"],ratio(Fraction(1,3)))
        self.assertEqual(control["relative_gain_drop"]["delta"],ratio(Fraction(-1,3)))
        self.assertEqual(control["coverage"]["score_coverage"]["status"],"WITHIN_THRESHOLD")
        self.assertEqual(control["brier_increase"]["fixed_topology"]["delta"],ratio(Fraction(0)))
        print("NETWORK_PROPAGATION_MONITOR_JSON="+json.dumps({
            "plan":rolling_monitor,"live_reference":monitor_reference,"live_final":monitor_final,
            "controlled_score_only_degradation":controlled_monitor,"unchanged_refresh_cached":True,
            "withdrawal_cleared_monitor":True},sort_keys=True),flush=True)
        # Independent cell-by-cell fractional scoring and reliability oracle.
        def reference_score(key,start,stop,steps):
            denominator=denominators[key]
            planned=(stop-start)*6*len(steps)
            known=0
            pairs=[]
            for i in range(start,stop):
                for step in steps:
                    for j,y in enumerate(adoption_truth[i][step]):
                        known+=int(y is not None)
                        if saved_forecasts[i] is not None and y is not None:
                            p=Fraction(reference_predictions[i][key][step][j],denominator)
                            pairs.append((p,y))
            scored=len(pairs)
            loss=sum(((p-y)**2 for p,y in pairs),Fraction(0))
            reliability=[]
            for numerator in range(denominator+1):
                probability=Fraction(numerator,denominator)
                ys=[y for p,y in pairs if p==probability]
                rate=Fraction(sum(ys),len(ys)) if ys else None
                reliability.append({"probability":ratio(probability),"scored_cells":len(ys),
                    "positive_outcomes":sum(ys),"observed_fraction":ratio(rate) if ys else None,
                    "signed_calibration_gap":ratio(rate-probability) if ys else None})
            return {"planned_cells":planned,"known_outcome_cells":known,
                "missing_outcome_cells":planned-known,
                "missing_forecast_cells":6*len(steps)*sum(f is None for f in saved_forecasts[start:stop]),
                "scored_cells":scored,"squared_loss_sum":ratio(loss),"reliability":reliability,
                "known_cell_brier":ratio(loss/scored) if scored else None,
                "complete_planned_brier":ratio(loss/planned) if scored==planned else None,
                "planned_brier_completion_range":{"lower":ratio(loss/planned),
                    "upper":ratio((loss+planned-scored)/planned)}}
        for count,observed in ((4,early_propagation),(8,propagation_report)):
            issued=sum(f is not None for f in saved_forecasts[:count])
            self.assertEqual(observed["issued_forecast_count"],issued)
            self.assertEqual(observed["missing_forecast_count"],count-issued)
            self.assertEqual(set(observed["scores"]),set(denominators))
            for key in denominators:
                for step,row in enumerate(observed["scores"][key]["horizons"]):
                    self.assertEqual(row,{"step":step+1,**reference_score(key,0,count,[step])})
                self.assertEqual(observed["scores"][key]["pooled"],reference_score(key,0,count,range(3)))
        self.assertEqual(propagation_report["issued_forecast_count"],6)
        self.assertEqual(propagation_report["scores"]["ndlib_1"]["pooled"]["squared_loss_sum"],
            ratio(Fraction(13)))
        self.assertEqual(propagation_report["scores"]["mixture_emphasis_2"]["pooled"]["scored_cells"],108)
        self.assertEqual([r["initial_status"] for r in propagation_report["trial_bindings"]],
            ["ELIGIBLE","ELIGIBLE","ELIGIBLE","ELIGIBLE","ELIGIBLE","ELIGIBLE",
                "INITIAL_DIFFERS_FROM_RECORDED_UPTAKE","INCOMPLETE_INITIAL_OR_UPTAKE"])
        # Independent validation arithmetic only on post-calibration trials.
        for stop,check in ((6,validation),(8,final_validation)):
            for key in ("seed_persistence","mixture_emphasis_2"):
                for step,row in enumerate(check["scores"][key]["horizons"]):
                    self.assertEqual(row,{"step":step+1,**reference_score(key,4,stop,[step])})
                self.assertEqual(check["scores"][key]["pooled"],reference_score(key,4,stop,range(3)))
            for step in range(3):
                rows=[(reference_predictions[i]["seed_persistence"][step][j],
                    Fraction(reference_predictions[i]["mixture_emphasis_2"][step][j],4),adoption_truth[i][step][j])
                    for i in range(4,stop) if saved_forecasts[i] is not None
                    for j in range(6) if adoption_truth[i][step][j] is not None]
                gain=sum(((p-y)**2-(q-y)**2 for p,q,y in rows),Fraction(0))
                planned=6*(stop-4)
                row=check["paired_brier_gain"]["horizons"][step]
                self.assertEqual(row,{"step":step+1,"planned_cells":planned,"scored_cells":len(rows),
                    "known_cell_brier_gain":ratio(Fraction(gain,len(rows))),
                    "complete_planned_brier_gain":ratio(Fraction(gain,planned)) if len(rows)==planned else None,
                    "planned_gain_completion_range":{"lower":ratio(Fraction(gain-planned+len(rows),planned)),
                        "upper":ratio(Fraction(gain+planned-len(rows),planned))}})
            row=check["paired_brier_gain"]["pooled"]
            self.assertEqual(row["planned_cells"],18*(stop-4))
            self.assertEqual(row["scored_cells"],36)
            self.assertEqual(row["known_cell_brier_gain"],ratio(Fraction(1,3)))
        self.assertFalse(propagation_report["model_selected"])
        self.assertFalse(propagation_report["task_score_records_used"])
        self.assertEqual(early_propagation,propagation.evaluate_propagation_forecasts(path,propagation_plan,
            **propagation_options,cursors=first_adoption_pins,forecasts=saved_forecasts[:4]))
        bad=deepcopy(saved_forecasts)
        bad[0]["models"]["mixture_emphasis_2"][0][0]^=1
        bad[0]["forecast_hash"]=_digest({k:v for k,v in bad[0].items() if k!="forecast_hash"})
        with self.assertRaisesRegex(ValueError,"does not replay exactly"):
            propagation.evaluate_propagation_forecasts(path,propagation_plan,
                **propagation_options,cursors=propagation_pins,forecasts=bad)
        wrong=deepcopy(propagation_pins)
        wrong["adoption"][2][0]=wrong["adoption"][1][0]
        with self.assertRaisesRegex(ValueError,"exact replayed commit"):
            propagation.evaluate_propagation_forecasts(path,propagation_plan,
                **propagation_options,cursors=wrong,forecasts=saved_forecasts)
        with self.assertRaisesRegex(ValueError,"before any source collection|withdrawal requires governance review"):
            propagation.freeze_propagation_observation_plan(path,diffusion_plan,
                **propagation_options,adoption_protocols=adoption_protocols)
        # The prior task-score withdrawal is irrelevant to this separate
        # adoption study. A late adoption revision preserves earlier pins;
        # adoption withdrawal blocks even a historical look.
        previous=next(x["active_packet_hash"] for x in last_adoption_receipt["slots"]
            if x["wave_id"]=="t7" and x["stream"]=="behavior")
        corrected={**last_adoption_packet,"source_revision":"adoption-late",
            "measurements":[1]*6}
        _,[revision]=stream(adoption_sources[-1],request("late-adoption","revise",at(39),corrected,
            predecessor=previous,review="synthetic-review:correction"))
        self.assertEqual(propagation_report,propagation.evaluate_propagation_forecasts(path,propagation_plan,
            **propagation_options,cursors=propagation_pins,forecasts=saved_forecasts))
        self.assertEqual(final_validation,propagation.validate_propagation_calibration(path,propagation_plan,prop_cal,
            **propagation_options,cursors=propagation_pins,forecasts=saved_forecasts))
        previous=next(x["active_packet_hash"] for x in revision["slots"]
            if x["wave_id"]=="t7" and x["stream"]=="behavior")
        withdrawn_adoption={**corrected,"source_revision":"adoption-withdrawn",
            "measurements":[None,1,1,1,1,1],"actor_status":["WITHDRAWN"]+["PRESENT"]*5}
        stream(adoption_sources[-1],request("withdraw-adoption","revise",at(40),withdrawn_adoption,
            predecessor=previous,review="synthetic-review:withdrawal"))
        with self.assertRaisesRegex(ValueError,"withdrawal requires governance review"):
            propagation.evaluate_propagation_forecasts(path,propagation_plan,
                **propagation_options,cursors=first_adoption_pins,forecasts=saved_forecasts[:4])
        with self.assertRaisesRegex(ValueError,"withdrawal requires governance review"):
            propagation.validate_propagation_calibration(path,propagation_plan,prop_cal,
                **propagation_options,cursors=validation_pins,forecasts=validation_forecasts)
        print("NETWORK_PROPAGATION_PROBABILITY_JSON="+json.dumps({
            "calibration":prop_cal,"complete_validation":validation,"final_validation":final_validation,
            "missing_calibration":missing_cal,"missing_validation":missing_validation,
            "independent_validation_arithmetic":True,"independent_exact_probability_reliability":True,
            "late_calibration_and_rehashed_selection_rejected":True,
            "late_revision_preserved_validation":True,"adoption_withdrawal_blocked":True},sort_keys=True),flush=True)
        print("NETWORK_PROPAGATION_OBSERVATION_JSON="+json.dumps({
            "plan_hash":propagation_plan["plan_hash"],"interim":early_propagation,"final":propagation_report,
            "independent_predictions_and_score_arithmetic":True,"late_issuance_and_tampered_forecast_rejected":True,
            "late_revision_preserved_pins":True,"adoption_withdrawal_blocked":True},sort_keys=True),flush=True)
        # Diffusion consumes only the frozen baseline, not the independent
        # score journal. Test actual baseline withdrawal separately.
        baseline_receipt=receipts.inspect_observation_store(path)
        prior=next(x["active_packet_hash"] for x in baseline_receipt["slots"]
            if x["wave_id"]=="w0" and x["stream"]=="behavior")
        baseline_withdrawn=packet(frozen,"behavior","w0",[None]+behavior[1:])
        baseline_withdrawn.update(source_revision="baseline-withdrawn",
            actor_status=["WITHDRAWN"]+["PRESENT"]*5)
        stream(path,request("withdraw-baseline","revise",at(39),baseline_withdrawn,
            predecessor=prior,review="synthetic-review:withdrawal"))
        with self.assertRaisesRegex(ValueError,"withdrawal requires governance review"):
            dp.evaluate_network_policy_diffusion(path,diffusion_plan)
        print("NETWORK_POLICY_DIFFUSION_JSON="+json.dumps({
            "plan_hash":diffusion_plan["plan_hash"],"report":diffusion,
            "independent_directed_trajectory_checks":True,"caller_rng_preserved":True,
            "late_registration_and_baseline_withdrawal_rejected":True},sort_keys=True),flush=True)
        print("NETWORK_POLICY_ROBUSTNESS_JSON="+json.dumps({
            "plan_hash":sensitivity_plan["plan_hash"],"final":robust,
            "independent_scenario_and_logging_checks":True,
            "prior_policy_recorded_estimates_preserved":True,
            "late_registration_and_withdrawal_rejected":True},sort_keys=True),flush=True)
        print("NETWORK_FIXED_BUDGET_POLICY_JSON="+json.dumps({
            "plan_hash":plan["plan_hash"],"interim":first,"final":report,
            "unsupported_budget":blocked["budget"],
            "unsupported_policy_report":blocked["recorded_assignment_policy"],
            "independent_exact_policy_and_signed_range_checks":True,
            "unsupported_and_zero_weight_distinguished":True,
            "withdrawal_blocked":True},sort_keys=True),flush=True)

    def test_direct_horizon_controls_coverage_exact_receipts_and_withdrawal(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        path=Path(temp.name)/"network"
        spec=protocol()
        spec["waves"]=[{"wave_id":f"w{i}","time_index":i,"observed_at":at(7*(i+1)),
            "receipt_deadline":at(7*(i+1),2)} for i in range(7)]
        frozen=op.freeze_observation_protocol(spec)
        plan=network.freeze_network_forecast_plan(frozen,initial_history_waves=3,horizons=[1,2])
        self.assertEqual([f["origin_wave_id"] for f in plan["folds"]],["w2","w3","w4"])
        for history,horizons in ((2,[1,2]),(3,[2,1]),(3,[1,1]),(3,[4]),(5,[1,2])):
            with self.subTest(history=history,horizons=horizons),self.assertRaises(ValueError):
                network.freeze_network_forecast_plan(frozen,initial_history_waves=history,horizons=horizons)
        receipts.initialize_observation_store(path,frozen)
        a={(0,1),(1,2),(2,3),(3,0)}
        b={(0,2),(1,3),(2,0),(3,1)}
        pins=[]
        forecasts=[]
        def cursor(row):
            return {"schema":CURSOR,**{k:row[k] for k in ("protocol_hash","sequence","checkpoint_hash")}}
        live_path=Path(temp.name)/"live"
        address=Path(temp.name)/"live.sock"
        receipts.initialize_observation_store(live_path,frozen)
        child,call=self._serve(live_path,address)
        with self.assertRaisesRegex(ValueError,"already in use"):
            receipts.inspect_observation_store(live_path)
        consumer=network.NetworkForecastConsumer(live_path,address,plan)
        def commit_both(*requests):
            count,rows=stream(path,*requests)
            actual=[call("submit",{"request":q})["receipt"] for q in requests]
            self.assertEqual([cursor(row) for row in actual],[cursor(row) for row in rows])
            return count,rows
        work=[]
        def packet(i,kind,values):
            p=op.observation_packet_template(frozen,stream=kind,wave_id=f"w{i}")
            p.update(source_revision=f"{kind}-{i}",actor_status=["PRESENT"]*4,measurements=values)
            return p
        for i in range(7):
            unknown=[(0,1)] if i==6 else []
            relation=packet(i,"relation",relation_rows(a if i%2==0 else b,unknown=unknown))
            behavior=packet(i,"behavior",[1,2,4,5])
            _,rows=commit_both(request(f"rel-{i}","submit",at(7*(i+1),.5),relation),
                request(f"beh-{i}","submit",at(7*(i+1),1),behavior))
            if i==2:
                with self.assertRaisesRegex(ValueError,"precedes mapped wave closure"):
                    network.issue_network_forecast(path,plan,origin_wave_id="w2",
                        history_cursors=pins+[cursor(rows[-1])])
            _,[closed]=commit_both(request(f"close-{i}","advance",at(7*(i+1),2)))
            pins.append(cursor(closed))
            with (patch.object(receipts,"_read_checkpoint",wraps=receipts._read_checkpoint) as reads,
                    patch.object(network,"_fit_horizons",wraps=network._fit_horizons) as fits,
                    patch.object(network,"_score_horizon",wraps=network._score_horizon) as scores):
                live=consumer.refresh(cursors=pins[:])
                actual=(reads.call_count,fits.call_count,scores.call_count)
            self.assertEqual(actual,(4 if i==0 else 3,int(2<=i<=4),
                (0,0,0,1,2,2,1)[i]))
            work.append(actual)
            self.assertEqual(live["sampled_head"],pins[-1])
            self.assertEqual(live["pinned_wave_count"],i+1)
            with (patch.object(receipts,"_read_checkpoint",side_effect=AssertionError("repeated read")),
                    patch.object(network,"_fit_horizons",side_effect=AssertionError("repeated fit")),
                    patch.object(network,"_score_horizon",side_effect=AssertionError("repeated score"))):
                self.assertEqual(consumer.refresh(cursors=pins[:]),live)
            if 2<=i<=4:
                forecast=network.issue_network_forecast(path,plan,origin_wave_id=f"w{i}",
                    history_cursors=pins[:])
                self.assertEqual(forecast["issuance_head"],pins[-1])
                direct=forecast["horizon_forecasts"]
                self.assertEqual(direct[0]["probability_present"]["direct_transition_frequency"],
                    {"absent":.5,"present":0.0})
                self.assertEqual(direct[1]["probability_present"]["direct_transition_frequency"],
                    {"absent":0.0,"present":1.0})
                self.assertEqual(direct[0]["model_origin_risk_counts"]["persistence"],{"absent":8,"present":4})
                forecasts.append(forecast)
                self.assertEqual(live["folds"][i-2]["forecast"],forecast)
            if i==3:
                self.assertEqual([t["status"] for t in live["folds"][0]["targets"]],
                    ["SCORED","PENDING_TARGET"])
                self.assertEqual(live["horizons"][0]["matured_origin_count"],1)
                self.assertEqual(live["horizons"][1]["matured_origin_count"],0)
                self.assertIsNotNone(live["horizons"][0]["matured_summary"])
                self.assertIsNone(live["horizons"][0]["complete_schedule_summary"])
                cold=network.NetworkForecastConsumer(live_path,address,plan)
                missed=cold.refresh(cursors=pins[:])
                self.assertEqual(missed["folds"][0]["status"],"MISSED_ISSUANCE")
                self.assertIsNone(missed["folds"][0]["forecast"])
                self.assertEqual(missed["folds"][1]["status"],"ISSUED")
                self.assertEqual(missed["horizons"][0]["matured_origin_count"],1)
                self.assertEqual(missed["horizons"][0]["scored_origin_count"],0)
                self.assertIsNone(missed["horizons"][0]["matured_summary"])
                saved_live=deepcopy(live)
                live["folds"][0]["forecast"]["forecast_hash"]="tampered"
                self.assertEqual(consumer.refresh(cursors=pins[:]),saved_live)
                live=saved_live
                with self.assertRaisesRegex(ValueError,"previously pinned"):
                    consumer.refresh(cursors=pins[:-1])
                with self.assertRaisesRegex(ValueError,"actual origin head"):
                    network.issue_network_forecast(path,plan,origin_wave_id="w2",history_cursors=pins[:3])
        manifest=[{"forecast":forecast,"target_cursors":pins[i+1:i+3]}
            for i,forecast in zip(range(2,5),forecasts)]
        report=network.evaluate_network_forecasts(path,plan,manifest)
        self.assertEqual(report["fold_count"],3)
        for fold,score in zip(live["folds"],report["scores"]):
            self.assertEqual([target["score"] for target in fold["targets"]],score["horizons"])
        for online,offline in zip(live["horizons"],report["horizons"]):
            self.assertEqual(online["scored_origin_count"],3)
            self.assertEqual(online["complete_schedule_summary"],offline)
        first=report["scores"][0]["horizons"]
        self.assertEqual((first[0]["observed_formations"],first[0]["observed_dissolutions"]),(4,4))
        self.assertEqual((first[1]["observed_formations"],first[1]["observed_dissolutions"]),(0,0))
        self.assertAlmostEqual(first[0]["models"]["persistence"]["brier_complete"],2/3)
        self.assertAlmostEqual(first[0]["models"]["direct_transition_frequency"]["brier_complete"],1/6)
        self.assertEqual(first[1]["models"]["direct_transition_frequency"]["brier_complete"],0)
        last=report["scores"][-1]["horizons"][1]
        self.assertEqual(last["transition_counts"]["present"]["unknown"],1)
        self.assertEqual(last["observed_dissolutions"],0)
        for model in last["models"].values():
            self.assertEqual((model["n_planned"],model["n_scored"]),(12,11))
            self.assertIsNone(model["brier_complete"])
            self.assertEqual(sum(row["n_missing_target"] for key,row in model["strata"].items()
                if key.split("|")[0]=="present"),1)
        comparison="direct_transition_frequency_minus_persistence"
        self.assertAlmostEqual(report["horizons"][0]["paired_brier_differences"][comparison],-.5)
        self.assertIsNone(report["horizons"][1]["paired_brier_differences"][comparison])
        self.assertFalse(report["probability_calibration_established"])
        self.assertAlmostEqual(report["horizons"][0]["models"]["direct_history_frequency"]["brier_complete"],0)
        self.assertIsNone(report["horizons"][1]["models"]["direct_history_frequency"]["brier_complete"])
        self.assertEqual(report["result_hash"],_digest({k:v for k,v in report.items() if k!="result_hash"}))
        forged=deepcopy(forecasts[0])
        forged["horizon_forecasts"][0]["probability_present"]["direct_transition_frequency"]["absent"]=.9
        forged["forecast_hash"]=_digest({k:v for k,v in forged.items() if k!="forecast_hash"})
        with self.assertRaisesRegex(ValueError,"does not replay exactly"):
            network.score_network_forecast(path,plan,forged,target_cursors=pins[3:5])
        with self.assertRaisesRegex(ValueError,"target cursors must follow"):
            network.score_network_forecast(path,plan,forecasts[0],target_cursors=pins[2:4])
        with self.assertRaisesRegex(ValueError,"all planned"):
            network.evaluate_network_forecasts(path,plan,manifest[:-1])
        # Later correction cannot silently replace the deadline-pinned
        # future endpoint, even when a newer store head is available.
        predecessor=next(slot["active_packet_hash"] for slot in closed["slots"]
            if slot["wave_id"]=="w6" and slot["stream"]=="relation")
        revised={**relation,"source_revision":"relation-6-late","measurements":relation_rows(a)}
        _,[late]=commit_both(request("late","revise",at(50),revised,
            predecessor=predecessor,review="synthetic-review:late-control"))
        self.assertEqual(network.evaluate_network_forecasts(path,plan,manifest),report)
        with (patch.object(receipts,"_read_checkpoint",wraps=receipts._read_checkpoint) as reads,
                patch.object(network,"_fit_horizons",side_effect=AssertionError("late refit")),
                patch.object(network,"_score_horizon",side_effect=AssertionError("late rescore"))):
            late_live=consumer.refresh(cursors=pins[:])
        self.assertEqual(reads.call_count,1)
        self.assertEqual(late_live["folds"],live["folds"])
        self.assertEqual(late_live["horizons"],live["horizons"])
        with self.assertRaisesRegex(ValueError,"previously pinned"):
            consumer.refresh(cursors=pins[:-1]+[cursor(late)])
        print("NETWORK_LIVE_CONTROL_JSON="+json.dumps({"work":work,
            "online_hash":live["result_hash"],"offline_hash":report["result_hash"],
            "summary":live["horizons"]},sort_keys=True),flush=True)
        with self.assertRaisesRegex(ValueError,"exceeds common availability"):
            network.score_network_forecast(path,plan,forecasts[-1],target_cursors=[pins[5],cursor(late)])
        # Empty or unsupported strata are not filled with a zero probability.
        from sociolab.partial_changes import _EndpointWave
        empty=_EndpointWave(0,"empty",tuple((k,0) for k,_ in
            op.blocks.row_masks(relation_rows(set()))))
        current=_EndpointWave(2,"current",op.blocks.row_masks(relation_rows(a)))
        missing_support=network._fit_horizons(plan["folds"][0],{
            0:(empty,None),1:(empty,None),2:(current,None)})[1]
        self.assertIsNone(missing_support["probability_present"]["direct_transition_frequency"]["present"])
        score=network._score_model(missing_support["probability_present"]["direct_transition_frequency"],
            network._counts(current,current,12),missing_support["model_origin_risk_counts"]["direct_transition_frequency"])
        self.assertEqual(score["strata"]["present"]["n_missing_prediction"],4)
        self.assertEqual(score["n_unsupported_stratum"],4)
        self.assertIsNone(score["brier_complete"])
        print("NETWORK_HORIZON_CONTROL_JSON="+json.dumps(report,sort_keys=True),flush=True)
        withdrawn={**behavior,"source_revision":"behavior-6-withdrawn",
            "actor_status":["WITHDRAWN","PRESENT","PRESENT","PRESENT"],"measurements":[None,2,4,5]}
        predecessor=next(slot["active_packet_hash"] for slot in closed["slots"]
            if slot["wave_id"]=="w6" and slot["stream"]=="behavior")
        commit_both(request("withdraw","revise",at(51),withdrawn,
            predecessor=predecessor,review="synthetic-review:withdrawal"))
        with self.assertRaisesRegex(ValueError,"withdrawal requires governance review"):
            network.evaluate_network_forecasts(path,plan,manifest)
        with (patch.object(network,"_fit_horizons",side_effect=AssertionError("withdrawn refit")),
                patch.object(network,"_score_horizon",side_effect=AssertionError("withdrawn score")),
                self.assertRaisesRegex(ValueError,"withdrawal requires governance review")):
            consumer.refresh(cursors=pins[:])
        self.assertFalse(consumer._forecasts)
        self.assertFalse(consumer._scores)
        self.assertTrue(all(point[0] is None and point[1] is None for point in consumer._selected.values()))
        call("shutdown",{})
        out,err=child.communicate(timeout=20)
        self.assertEqual(child.returncode,0,(out,err))


    def test_past_only_structural_known_law_and_partial_feature_strata(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        path=Path(temp.name)/"structural"
        spec=protocol()
        spec["retention_until"]=at(120)
        spec["waves"]=[{"wave_id":f"w{i}","time_index":i,"observed_at":at(7*(i+1)),
            "receipt_deadline":at(7*(i+1),2)} for i in range(12)]
        frozen=op.freeze_observation_protocol(spec)
        plan=network.freeze_network_forecast_plan(frozen,initial_history_waves=8,horizons=[1])
        receipts.initialize_observation_store(path,frozen)
        pairs={(i,j) for i in range(4) for j in range(4) if i!=j}
        edges={(0,1),(1,2),(2,3),(3,1)}
        pins=[]
        forecasts=[]
        # Independent known-law generator. The next endpoint is present
        # iff exactly one of the reverse tie and common out-neighbor exists.
        # This does not call the forecast partition or estimation routines.
        for i in range(12):
            packets=[]
            for kind,values in (("relation",relation_rows(edges)),("behavior",[1,2,4,5])):
                packet=op.observation_packet_template(frozen,stream=kind,wave_id=f"w{i}")
                packet.update(source_revision=f"{kind}-{i}",actor_status=["PRESENT"]*4,measurements=values)
                packets.append(packet)
            _,rows=stream(path,request(f"rel-{i}","submit",at(7*(i+1),.5),packets[0]),
                request(f"beh-{i}","submit",at(7*(i+1),1),packets[1]),
                request(f"close-{i}","advance",at(7*(i+1),2)))
            pins.append({"schema":CURSOR,**{k:rows[-1][k] for k in
                ("protocol_hash","sequence","checkpoint_hash")}})
            if 7<=i<=10:
                forecast=network.issue_network_forecast(path,plan,origin_wave_id=f"w{i}",
                    history_cursors=pins[:])
                estimates=forecast["horizon_forecasts"][0]
                for name,counts in estimates["model_origin_risk_counts"].items():
                    self.assertEqual(sum(counts.values()),12,name)
                for key,count in estimates["model_origin_risk_counts"]["direct_shared_neighbor_frequency"].items():
                    if count:
                        parts=key.split("|")
                        expected=float((parts[2]=="present")!=(parts[3]=="present"))
                        self.assertEqual(estimates["probability_present"]["direct_shared_neighbor_frequency"][key],expected)
                forecasts.append(forecast)
            edges={(i,j) for i,j in pairs if ((j,i) in edges)!=any(
                (i,k) in edges and (j,k) in edges for k in range(4) if k!=i and k!=j)}
        manifest=[{"forecast":f,"target_cursors":[pins[i+1]]} for i,f in zip(range(7,11),forecasts)]
        report=network.evaluate_network_forecasts(path,plan,manifest)
        models=report["horizons"][0]["models"]
        self.assertEqual(report["fold_count"],4)
        for name,model in models.items():
            self.assertEqual((model["n_planned"],model["n_scored"]),(48,48),name)
        self.assertEqual(models["direct_shared_neighbor_frequency"]["brier_complete"],0)
        self.assertLess(models["direct_reciprocal_frequency"]["brier_complete"],
            models["direct_history_frequency"]["brier_complete"])
        self.assertLess(models["direct_shared_neighbor_frequency"]["brier_complete"],
            models["direct_reciprocal_frequency"]["brier_complete"])
        self.assertEqual(report,network.evaluate_network_forecasts(path,plan,manifest))

        # Unknown reverse and common-neighbor states cannot masquerade as
        # absent. A known positive witness remains sufficient for a shared
        # out-neighbor even with other unresolved candidate neighbors.
        from sociolab.partial_changes import _EndpointWave
        def wave(index,positive,unknown=()):
            return _EndpointWave(index,str(index),op.blocks.row_masks(relation_rows(positive,unknown=unknown)))
        previous=wave(0,{(0,1)})
        partial=wave(1,{(0,2),(1,2)},unknown=[(1,0),(0,3),(1,3)])
        strata=network._feature_partitions(partial,previous)
        def key_for(name,i,j):
            return next(key for key,mask in strata[name][i].items() if mask&(1<<j))
        self.assertEqual(key_for("direct_shared_neighbor_frequency",0,1),
            "absent|present|unknown|present")
        no_witness=wave(1,{(0,2)},unknown=[(1,0),(0,3),(1,3)])
        strata=network._feature_partitions(no_witness,previous)
        self.assertEqual(key_for("direct_shared_neighbor_frequency",0,1),
            "absent|present|unknown|unknown")
        known_none=wave(1,{(0,2)},unknown=[(1,0)])
        strata=network._feature_partitions(known_none,previous)
        self.assertEqual(key_for("direct_shared_neighbor_frequency",0,1),
            "absent|present|unknown|absent")
        for name,partition in strata.items():
            for i,groups in enumerate(partition):
                masks=list(groups.values())
                self.assertEqual(sum(x.bit_count() for x in masks),known_none.masks[i][0].bit_count())
                self.assertEqual(sum(masks),known_none.masks[i][0])
        # The very same origin-known risk set includes unknown features.
        # Even if a later target is fully observed, a missing required
        # feature cannot produce a probability or a complete comparison.
        name="direct_shared_neighbor_frequency"
        risk=network._partition_risk(strata[name],network.STRATA[name])
        probabilities={key:None if "unknown" in key.split("|") else .5 for key in risk}
        table=network._stratified_counts(strata[name],previous,network.STRATA[name])
        score=network._score_model(probabilities,table,risk)
        self.assertEqual(score["n_planned"],11)
        self.assertGreater(score["n_unknown_required_feature"],0)
        self.assertEqual(score["n_scored"],score["n_planned"]-score["n_unknown_required_feature"])
        self.assertIsNone(score["brier_complete"])
        print("NETWORK_STRUCTURAL_CONTROL_JSON="+json.dumps(report,sort_keys=True),flush=True)


    def test_online_monitor_separates_structural_change_error_missing_target_and_issuance(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        path=Path(temp.name)/"monitor"
        address=Path(temp.name)/"monitor.sock"
        spec=protocol()
        spec["retention_until"]=at(120)
        spec["waves"]=[{"wave_id":f"w{i}","time_index":i,"observed_at":at(7*(i+1)),
            "receipt_deadline":at(7*(i+1),2)} for i in range(8)]
        frozen=op.freeze_observation_protocol(spec)
        plan=network.freeze_network_forecast_plan(frozen,initial_history_waves=3,horizons=[1,2])
        settings={"reference_origins":2,"rolling_origins":2,"brier_increase":.2,
            "coverage_drop":.04,"transition_rate_change":.2}
        monitor=network.freeze_network_monitor_plan(plan,**settings)
        for invalid in ({"reference_origins":1},{"rolling_origins":4},{"coverage_drop":0},
                {"brier_increase":float("nan")},{"transition_rate_change":True}):
            with self.subTest(invalid=invalid),self.assertRaises(ValueError):
                network.freeze_network_monitor_plan(plan,**{**settings,**invalid})
        receipts.initialize_observation_store(path,frozen)
        child,call=self._serve(path,address)
        tampered=deepcopy(monitor)
        tampered["thresholds"]["coverage_drop"]=.3
        with self.assertRaisesRegex(ValueError,"does not replay exactly"):
            network.NetworkForecastConsumer(path,address,plan,monitor_plan=tampered)
        warm=network.NetworkForecastConsumer(path,address,plan,monitor_plan=monitor)
        # The same eight-wave service admits an extra origin for horizon 1
        # alone, exercising a second overlapping rolling window without
        # relaxing the existing bridge capacity.
        single_plan=network.freeze_network_forecast_plan(frozen,initial_history_waves=3,horizons=[1])
        single_monitor=network.freeze_network_monitor_plan(single_plan,**settings)
        single=network.NetworkForecastConsumer(path,address,single_plan,monitor_plan=single_monitor)
        pins=[]
        a={(0,1),(1,2),(2,3),(3,0)}
        b={(0,2),(1,3),(2,0),(3,1)}
        # The outcome generator is independent: stable network A, switch to B,
        # then lose exactly one target measurement. The four actors persist.
        for i in range(8):
            packets=[]
            unknown=[(0,2)] if i==7 else []
            for kind,values in (("relation",relation_rows(a if i<6 else b,unknown=unknown)),
                    ("behavior",[1,2,4,5])):
                packet=op.observation_packet_template(frozen,stream=kind,wave_id=f"w{i}")
                packet.update(source_revision=f"{kind}-{i}",actor_status=["PRESENT"]*4,measurements=values)
                packets.append(packet)
            for q in (request(f"rel-{i}","submit",at(7*(i+1),.5),packets[0]),
                    request(f"beh-{i}","submit",at(7*(i+1),1),packets[1]),
                    request(f"close-{i}","advance",at(7*(i+1),2))):
                closed=call("submit",{"request":q})["receipt"]
            pins.append({"schema":CURSOR,**{k:closed[k] for k in
                ("protocol_hash","sequence","checkpoint_hash")}})
            with patch.object(network,"_monitor_window",wraps=network._monitor_window) as work:
                live=warm.refresh(cursors=pins[:])
            self.assertEqual(work.call_count,(0,0,0,0,1,1,1,1)[i])
            with patch.object(network,"_monitor_window",wraps=network._monitor_window) as work:
                single_live=single.refresh(cursors=pins[:])
            self.assertEqual(work.call_count,(0,0,0,0,1,0,1,1)[i])
            single_horizon=single_live["monitoring"]["horizons"][0]
            monitored=live["monitoring"]
            one,two=monitored["horizons"]
            if i<6:
                self.assertEqual(one["status"],"WARMUP")
                self.assertEqual(two["status"],"WARMUP")
            if i==3:
                # Cold startup misses the first planned issuance, but the
                # original observation pair still belongs to its reference.
                cold=network.NetworkForecastConsumer(path,address,plan,monitor_plan=monitor)
            if i>=3:
                cold_report=cold.refresh(cursors=pins[:])["monitoring"]
            if i==6:
                self.assertEqual(one["status"],"READY")
                self.assertEqual(two["status"],"WARMUP")
                first=deepcopy(one["comparisons"][0])
                reference=one["reference"]
                rolling=first["rolling"]
                self.assertEqual((reference["n_universe_dyads"],reference["issued_origin_count"]),(24,2))
                self.assertEqual(reference["models"]["persistence"]["brier_complete_origin_known"],0)
                self.assertAlmostEqual(rolling["models"]["persistence"]["brier_complete_origin_known"],1/3)
                self.assertEqual(rolling["formation_rate_complete"],.25)
                self.assertEqual(rolling["dissolution_rate_complete"],.5)
                self.assertEqual(first["signals"]["models"]["persistence"]["brier_increase"]["status"],
                    "THRESHOLD_CROSSED")
                self.assertEqual(first["signals"]["observed_structure"]["formation_rate_complete"]["status"],
                    "THRESHOLD_CROSSED")
                self.assertEqual(first["signals"]["coverage"]["target_coverage_on_origin_risk"]["status"],
                    "WITHIN_THRESHOLD")
                self.assertEqual(first["signals"]["paired_relative_error_increase"][
                    "direct_transition_frequency_minus_persistence"]["status"],"WITHIN_THRESHOLD")
                missed=cold_report["horizons"][0]
                self.assertEqual(missed["reference"]["missed_origin_count"],1)
                self.assertEqual(missed["reference"]["transition_counts"],reference["transition_counts"])
                self.assertEqual(missed["comparisons"][0]["signals"]["models"]["persistence"][
                    "brier_increase"]["status"],"NOT_ESTIMABLE")
                self.assertEqual(missed["comparisons"][0]["signals"]["observed_structure"],
                    first["signals"]["observed_structure"])
            if i>=6:
                self.assertEqual(one["comparisons"][0],first)
                self.assertEqual(single_horizon["comparisons"][0],first)
            if i==7:
                self.assertEqual(two["status"],"READY")
        self.assertEqual(len(one["comparisons"]),1)
        self.assertEqual(len(two["comparisons"]),1)
        self.assertEqual(len(single_horizon["comparisons"]),2)
        # Horizon 1 on the single-horizon schedule advances to a second
        # window; that window includes the incomplete last target.
        second=single_horizon["comparisons"][1]
        self.assertEqual(second["rolling"]["n_target_known_on_origin_risk"],23)
        self.assertEqual(second["signals"]["coverage"]["target_coverage_on_origin_risk"]["status"],
            "THRESHOLD_CROSSED")
        self.assertEqual(second["signals"]["models"]["persistence"]["brier_increase"]["status"],
            "NOT_ESTIMABLE")
        partial=two["comparisons"][0]
        self.assertEqual(partial["rolling"]["n_target_known_on_origin_risk"],23)
        self.assertAlmostEqual(partial["rolling"]["target_coverage_on_origin_risk"],23/24)
        self.assertIsNone(partial["rolling"]["formation_rate_complete"])
        self.assertEqual(partial["rolling"]["dissolution_rate_complete"],1)
        self.assertEqual(partial["rolling"]["observed_formations"],7)
        self.assertEqual(partial["rolling"]["observed_dissolutions"],8)
        self.assertEqual(partial["signals"]["coverage"]["target_coverage_on_origin_risk"]["status"],
            "THRESHOLD_CROSSED")
        self.assertEqual(partial["signals"]["models"]["persistence"]["score_coverage_drop"]["status"],
            "THRESHOLD_CROSSED")
        self.assertEqual(partial["signals"]["models"]["persistence"]["brier_increase"]["status"],
            "NOT_ESTIMABLE")
        self.assertEqual(partial["signals"]["observed_structure"]["formation_rate_complete"]["status"],
            "NOT_ESTIMABLE")
        self.assertFalse(monitored["thresholds_are_statistical_tests"])
        self.assertFalse(monitored["automatic_model_update"])
        self.assertEqual(monitored["result_hash"],_digest({k:v for k,v in monitored.items() if k!="result_hash"}))
        saved=deepcopy(live)
        live["monitoring"]["horizons"][0]["reference"]["origin_count"]=100
        with patch.object(network,"_monitor_window",side_effect=AssertionError("repeated monitor window")):
            self.assertEqual(warm.refresh(cursors=pins[:]),saved)
            self.assertEqual(single.refresh(cursors=pins[:]),single_live)
        revised={**packets[0],"source_revision":"relation-7-late","measurements":relation_rows(b)}
        predecessor=next(slot["active_packet_hash"] for slot in closed["slots"]
            if slot["wave_id"]=="w7" and slot["stream"]=="relation")
        call("submit",{"request":request("late","revise",at(65),revised,
            predecessor=predecessor,review="synthetic-review:late-control")})
        with patch.object(network,"_monitor_window",side_effect=AssertionError("late monitor recompute")):
            self.assertEqual(warm.refresh(cursors=pins[:])["monitoring"],saved["monitoring"])
            self.assertEqual(single.refresh(cursors=pins[:])["monitoring"],single_live["monitoring"])
        withdrawn={**packets[1],"source_revision":"behavior-7-withdrawn",
            "actor_status":["WITHDRAWN","PRESENT","PRESENT","PRESENT"],"measurements":[None,2,4,5]}
        predecessor=next(slot["active_packet_hash"] for slot in closed["slots"]
            if slot["wave_id"]=="w7" and slot["stream"]=="behavior")
        call("submit",{"request":request("withdraw","revise",at(66),withdrawn,
            predecessor=predecessor,review="synthetic-review:withdrawal")})
        with self.assertRaisesRegex(ValueError,"withdrawal requires governance review"):
            warm.refresh(cursors=pins[:])
        self.assertFalse(warm._monitor_cache)
        with self.assertRaisesRegex(ValueError,"withdrawal requires governance review"):
            single.refresh(cursors=pins[:])
        self.assertFalse(single._monitor_cache)
        print("NETWORK_MONITOR_CONTROL_JSON="+json.dumps({
            "monitor_hash":saved["monitoring"]["result_hash"],
            "first_rolling_one":first["signals"],"last_rolling_two":partial["signals"]},sort_keys=True),flush=True)
        call("shutdown",{})
        out,err=child.communicate(timeout=20)
        self.assertEqual(child.returncode,0,(out,err))


    def test_registered_dependent_network_monitor_replicates(self):
        spec=protocol()
        spec["actors"]=[f"p-{i:016x}" for i in range(1,13)]
        spec["retention_until"]=at(120)
        spec["waves"]=[{"wave_id":f"w{i}","time_index":i,"observed_at":at(7*(i+1)),
            "receipt_deadline":at(7*(i+1),2)} for i in range(14)]
        frozen=op.freeze_observation_protocol(spec)
        plan=network.freeze_network_forecast_plan(frozen,initial_history_waves=4,horizons=[1,2])
        monitor=network.freeze_network_monitor_plan(plan,reference_origins=2,rolling_origins=2,
            brier_increase=.2,coverage_drop=.1,transition_rate_change=.2)
        settings={"seeds":{"stationary":[101,102,103,104],"regime_change":[201,202,203,204],
            "observation_loss":[301,302,303,304]},"change_wave_index":9,
            "baseline_flip_rate":.04,"regime_phases":[{"phase_id":"changed","flip_rates":[.8]*5}],"missing_rows":3}
        design=study.freeze_network_monitor_study(plan,monitor,**settings)
        for invalid in ({"change_wave_index":8},{"change_wave_index":11},
                {"regime_phases":[{"phase_id":"changed","flip_rates":[.01]*5}]},{"missing_rows":12},
                {"seeds":{**settings["seeds"],"stationary":[101,101,103,104]}}):
            with self.subTest(invalid=invalid),self.assertRaises(ValueError):
                study.freeze_network_monitor_study(plan,monitor,**{**settings,**invalid})
        tampered=deepcopy(design)
        tampered["baseline_flip_rate"]=.05
        with self.assertRaisesRegex(ValueError,"does not replay exactly"):
            study.run_network_monitor_study(tampered)
        report=study.run_network_monitor_study(design)
        self.assertEqual(report["replicate_count"],12)
        self.assertEqual(len({row["protocol_hash"] for row in report["replicates"]}),12)
        self.assertEqual(len({row["final_checkpoint_hash"] for row in report["replicates"]}),12)
        self.assertTrue(all(row["committed_request_count"]==28 and row["forecast_count"]==9
            for row in report["replicates"]))
        persistence="model.persistence.brier_increase"
        for i,h in enumerate((1,2)):
            null,shift,loss=(report["conditions"][c]["horizons"][i]["signals"] for c in study.CONDITIONS)
            self.assertEqual(report["conditions"]["stationary"]["horizons"][i]["horizon"],h)
            self.assertEqual(null[persistence]["prechange_false_alarms"],
                {"n_planned":4,"n_alarm":0,"n_no_alarm":4,"n_not_estimable":0,
                    "alarm_fraction_all_planned":0.0,"alarm_fraction_bounds":[0.0,0.0]})
            self.assertIsNone(null[persistence]["postchange_alarms"])
            self.assertEqual(shift[persistence]["prechange_false_alarms"]["n_no_alarm"],4)
            self.assertEqual(shift[persistence]["postchange_alarms"]["n_alarm"],4)
            self.assertEqual(shift[persistence]["delay_among_detected_only"],
                {"n_detected":4,"minimum_waves":0,"maximum_waves":0,"mean_waves":0})
            self.assertEqual(shift["coverage.origin_coverage"]["postchange_alarms"]["n_no_alarm"],4)
            self.assertEqual(shift["coverage.target_coverage_on_origin_risk"]["postchange_alarms"]["n_no_alarm"],4)
            self.assertEqual(loss["coverage.target_coverage_on_origin_risk"]["postchange_alarms"]["n_alarm"],4)
            self.assertEqual(loss["coverage.origin_coverage"]["postchange_alarms"]["n_alarm"],4)
            self.assertEqual(loss["coverage.target_coverage_on_origin_risk"]["delay_among_detected_only"]["maximum_waves"],0)
            self.assertEqual(loss["coverage.origin_coverage"]["delay_among_detected_only"]["maximum_waves"],h)
            missing=loss[persistence]["postchange_alarms"]
            self.assertEqual((missing["n_alarm"],missing["n_not_estimable"]),(0,4))
            self.assertIsNone(missing["alarm_fraction_all_planned"])
            self.assertEqual(missing["alarm_fraction_bounds"],[0.0,1.0])
            self.assertEqual(loss["structure.formation_rate_complete"]["postchange_alarms"]["n_not_estimable"],4)
            self.assertEqual(loss["coverage.issuance_coverage"]["postchange_alarms"]["n_no_alarm"],4)
        for row in report["replicates"]:
            for horizon in row["horizons"]:
                for signal in horizon["signals"].values():
                    self.assertEqual(len(signal["windows"]),6)
                    if row["condition"]!="stationary":
                        self.assertEqual(signal["prechange"]["n_windows"],3-horizon["horizon"])
                        self.assertEqual(signal["prechange"]["n_windows"]+signal["postchange"]["n_windows"],6)
        self.assertFalse(report["statistical_significance_established"])
        self.assertFalse(report["live_transport_capacity_established"])
        self.assertEqual(report["result_hash"],_digest({k:v for k,v in report.items() if k!="result_hash"}))
        print("NETWORK_MONITOR_REPLICATION_JSON="+json.dumps({
            "plan_hash":design["plan_hash"],"report_hash":report["result_hash"],
            "replicates":[{k:v for k,v in row.items() if k!="horizons"} for row in report["replicates"]],
            "conditions":report["conditions"]},sort_keys=True),flush=True)


    def test_registered_monitor_threshold_calibration_and_untouched_holdout(self):
        spec=protocol()
        spec["actors"]=[f"p-{i:016x}" for i in range(1,13)]
        spec["retention_until"]=at(120)
        spec["waves"]=[{"wave_id":f"w{i}","time_index":i,"observed_at":at(7*(i+1)),
            "receipt_deadline":at(7*(i+1),2)} for i in range(14)]
        plan=network.freeze_network_forecast_plan(op.freeze_observation_protocol(spec),
            initial_history_waves=4,horizons=[1,2])
        monitor=network.freeze_network_monitor_plan(plan,reference_origins=2,rolling_origins=2,
            brier_increase=.2,coverage_drop=.1,transition_rate_change=.2)
        # Use a less extreme shift than R6f.4b, and a distinct, smaller
        # shift in the untouched holdout. All settings precede execution.
        cal_seeds={"stationary":[401,402,403],"regime_change":[411,412,413],
            "observation_loss":[421,422,423]}
        test_seeds={"stationary":[501,502,503],"regime_change":[511,512,513],
            "observation_loss":[521,522,523]}
        settings={"change_wave_index":9,"baseline_flip_rate":.06,"missing_rows":3}
        train=study.freeze_network_monitor_study(plan,monitor,seeds=cal_seeds,
            regime_phases=[{"phase_id":"changed","flip_rates":[.45]*5}],**settings)
        held=study.freeze_network_monitor_study(plan,monitor,seeds=test_seeds,
            regime_phases=[{"phase_id":"changed","flip_rates":[.24]*5}],**settings)
        candidates={"brier_increase":[.05,.12,.2,.35,.9],
            "coverage_drop":[.05,.1,.2,.3],
            "transition_rate_change":[.05,.1,.2,.35,.9]}
        gates={"maximum_false_alarm":1/3,"minimum_detection":2/3}
        frozen=calibration.freeze_network_monitor_calibration(train,held,candidates=candidates,**gates)
        with self.assertRaisesRegex(ValueError,"disjoint"):
            calibration.freeze_network_monitor_calibration(train,train,candidates=candidates,**gates)
        with self.assertRaisesRegex(ValueError,"sorted distinct"):
            calibration.freeze_network_monitor_calibration(train,held,
                candidates={**candidates,"coverage_drop":[.1,.1]},**gates)
        forged=deepcopy(frozen)
        forged["minimum_detection"]=1
        with self.assertRaisesRegex(ValueError,"does not replay exactly"):
            calibration.run_network_monitor_calibration(forged)
        with patch.object(study,"run_network_monitor_study",wraps=study.run_network_monitor_study) as runs:
            result=calibration.run_network_monitor_calibration(frozen)
        self.assertEqual(runs.call_count,2)
        self.assertEqual(runs.call_args_list[0].args[0],train)
        policy=result["selected_policy"]
        self.assertIsNotNone(policy)
        actual_holdout=runs.call_args_list[1].args[0]
        self.assertEqual(actual_holdout["seeds"],test_seeds)
        self.assertEqual(actual_holdout["regime_phases"],[{"phase_id":"changed","flip_rates":[.24]*5}])
        self.assertEqual(actual_holdout["monitor_plan"]["thresholds"],policy["thresholds"])
        self.assertEqual(policy["holdout_study_plan_hash"],actual_holdout["plan_hash"])
        self.assertEqual(policy["holdout_monitor_plan_hash"],actual_holdout["monitor_plan"]["plan_hash"])
        self.assertEqual(policy["policy_hash"],_digest({k:v for k,v in policy.items() if k!="policy_hash"}))
        self.assertEqual(policy["thresholds"]["coverage_drop"],.1)
        self.assertEqual(result["calibration_report"]["replicate_count"],9)
        self.assertEqual(result["holdout_report"]["replicate_count"],9)
        cal_rows=result["calibration_report"]["replicates"]
        held_rows=result["holdout_report"]["replicates"]
        self.assertFalse({r["protocol_hash"] for r in cal_rows}&{r["protocol_hash"] for r in held_rows})
        self.assertTrue(all(r["committed_request_count"]==28 and r["forecast_count"]==9
            for r in cal_rows+held_rows))
        for family in calibration.FAMILIES:
            family_result=result["calibration_candidates"][family]
            rows=family_result["candidates"]
            self.assertEqual([r["threshold"] for r in rows],candidates[family])
            eligible=[r for r in rows if r["eligible"]]
            chosen=min(eligible,key=lambda r:(-r["worst_detection_lower_bound"],
                r["worst_false_alarm_upper_bound"],r["worst_mean_miss_penalized_delay"],-r["threshold"]))
            self.assertEqual(family_result["selected_threshold"],chosen["threshold"])
            self.assertEqual(policy["thresholds"][family],chosen["threshold"])
            self.assertLessEqual(chosen["worst_false_alarm_upper_bound"],gates["maximum_false_alarm"])
            self.assertGreaterEqual(chosen["worst_detection_lower_bound"],gates["minimum_detection"])
            self.assertFalse(rows[-1]["eligible"])
            validation=result["holdout_validation"][family]
            self.assertEqual(validation["threshold"],chosen["threshold"])
            # Independent verification: selected candidate reclassification
            # must agree with actual held-out monitor status aggregation.
            _,positive,_=calibration.FAMILIES[family]
            for detail in validation["details"]:
                horizon=next(h for h in result["holdout_report"]["conditions"][positive]["horizons"]
                    if h["horizon"]==detail["horizon"])
                direct=horizon["signals"][detail["signal"]]
                self.assertEqual(detail["detection"],direct["postchange_alarms"])
                self.assertEqual(detail["delay_among_detected_only"],direct["delay_among_detected_only"])
        coverage=result["holdout_validation"]["coverage_drop"]
        self.assertEqual(coverage["worst_false_alarm_upper_bound"],0)
        self.assertEqual(coverage["worst_detection_lower_bound"],1)
        for h in result["holdout_report"]["conditions"]["observation_loss"]["horizons"]:
            self.assertEqual(h["signals"]["model.persistence.brier_increase"]["postchange_alarms"][
                "n_not_estimable"],3)
        self.assertEqual(result["status"],"HELDOUT_GATES_MET" if all(
            row["meets_registered_gates"] for row in result["holdout_validation"].values())
            else "HELDOUT_GATES_NOT_MET")
        self.assertFalse(result["holdout_used_for_selection"])
        self.assertFalse(result["thresholds_reselected_after_holdout"])
        self.assertFalse(result["automatic_model_update"])
        self.assertEqual(result["result_hash"],_digest({k:v for k,v in result.items() if k!="result_hash"}))
        # Reuse the real calibration artifact for an impossible registered
        # threshold grid to exercise the holdout-access gate without another
        # expensive receipt run. It must not execute any held-out study.
        impossible=calibration.freeze_network_monitor_calibration(train,held,
            candidates={**candidates,"brier_increase":[.9,1.0]},**gates)
        with patch.object(study,"run_network_monitor_study",
                return_value=result["calibration_report"]) as runs:
            refused=calibration.run_network_monitor_calibration(impossible)
        runs.assert_called_once_with(train)
        self.assertEqual(refused["status"],"NO_ELIGIBLE_POLICY")
        self.assertIsNone(refused["selected_policy"])
        self.assertIsNone(refused["holdout_report"])
        self.assertIsNone(refused["holdout_validation"])
        print("NETWORK_MONITOR_CALIBRATION_JSON="+json.dumps({
            "plan_hash":frozen["plan_hash"],"report_hash":result["result_hash"],
            "policy":policy,"status":result["status"],
            "calibration_candidates":result["calibration_candidates"],
            "holdout_validation":result["holdout_validation"]},sort_keys=True),flush=True)


    def test_prospective_network_adaptation_on_new_committed_trajectories(self):
        evidence_path=Path(__file__).resolve().parents[1]/(
            "docs/experiments/2026-11-28-llm/native-run-59-network-monitor-calibration.json")
        evidence=json.loads(evidence_path.read_text(encoding="utf-8"))
        self.assertEqual(evidence["head_sha"],"e4b318cfa2d1963ead45385df7f9cb6630940f00")
        self.assertEqual(evidence["source_run_id"],46295771672)
        self.assertEqual(evidence["status"],"HELDOUT_GATES_MET")
        policy=evidence["selected_policy"]
        spec=protocol()
        spec["actors"]=[f"p-{i:016x}" for i in range(1,13)]
        spec["retention_until"]=at(120)
        spec["waves"]=[{"wave_id":f"w{i}","time_index":i,"observed_at":at(7*(i+1)),
            "receipt_deadline":at(7*(i+1),2)} for i in range(16)]
        plan=network.freeze_network_forecast_plan(op.freeze_observation_protocol(spec),
            initial_history_waves=4,horizons=[1,2])
        monitor=network.freeze_network_monitor_plan(plan,reference_origins=2,rolling_origins=2,
            **policy["thresholds"])
        design=study.freeze_network_monitor_study(plan,monitor,
            seeds={"stationary":[601,602,603],"regime_change":[611,612,613],
                "observation_loss":[621,622,623]},change_wave_index=9,
            baseline_flip_rate=.06,regime_phases=[{"phase_id":"changed","flip_rates":[.40]*7}],missing_rows=3)
        settings={"selected_policy":policy,"excluded_seeds":evidence["declared_prior_seeds"],
            "rolling_history_waves":4,"minimum_known_pairs_per_state":8,"minimum_refit_gap_waves":2}
        frozen=adaptation.freeze_network_adaptation_study(design,**settings)
        with self.assertRaisesRegex(ValueError,"disjoint"):
            adaptation.freeze_network_adaptation_study(design,**{
                **settings,"excluded_seeds":sorted(settings["excluded_seeds"]+[601])})
        with self.assertRaisesRegex(ValueError,"support every horizon"):
            adaptation.freeze_network_adaptation_study(design,**{**settings,"rolling_history_waves":2})
        forged=deepcopy(frozen)
        forged["minimum_refit_gap_waves"]=1
        with self.assertRaisesRegex(ValueError,"does not replay exactly"):
            adaptation.run_network_adaptation_study(forged)
        result=adaptation.run_network_adaptation_study(frozen)
        self.assertEqual(len(result["replicates"]),9)
        self.assertEqual(result["plan_hash"],frozen["plan_hash"])
        for row in result["replicates"]:
            self.assertEqual(row["committed_request_count"],32)
            self.assertEqual(len(row["forecasts"]),11)
            self.assertEqual(len(row["scores"]),22)
            condition=row["condition"]
            for h in (1,2):
                refits=[r["origin_wave_index"] for r in row["refits"] if r["horizon"]==h]
                self.assertEqual(refits,[9,11,13] if condition=="regime_change" else [])
                group=next(g for g in row["horizons"] if g["horizon"]==h)
                work=group["logical_training_work"]
                self.assertEqual(work["fixed"]["logical_fit_count"],1)
                self.assertEqual(work["expanding"]["logical_fit_count"],11)
                self.assertEqual(work["rolling"]["logical_fit_count"],11)
                self.assertEqual(work["drift_triggered"]["logical_fit_count"],1+len(refits))
                self.assertEqual(group["all_origins"]["origin_count"],11)
                self.assertEqual(group["late_origins"]["origin_count"],5)
                if condition=="observation_loss":
                    self.assertTrue(all(m["brier_full_universe"] is None
                        for m in group["late_origins"]["models"].values()))
                else:
                    self.assertTrue(all(m["brier_full_universe"] is not None
                        for m in group["late_origins"]["models"].values()))
                if condition!="regime_change" and condition!="observation_loss":
                    self.assertEqual(group["all_origins"]["paired_brier_differences"][
                        "drift_triggered_minus_fixed"],0)
                last=None
                for forecast in row["forecasts"]:
                    index=forecast["origin_wave_index"]
                    estimate=next(x for x in forecast["horizons"] if x["horizon"]==h)
                    arms=estimate["arms"]
                    self.assertEqual(forecast["issuance_head"]["sequence"],2*(index+1))
                    self.assertEqual(forecast["forecast_hash"],_digest(
                        {k:v for k,v in forecast.items() if k!="forecast_hash"}))
                    self.assertEqual(arms["fixed"]["end_wave_index"],3)
                    self.assertEqual(arms["expanding"]["start_wave_index"],0)
                    self.assertEqual(arms["expanding"]["end_wave_index"],index)
                    self.assertEqual(arms["rolling"]["start_wave_index"],index-3)
                    self.assertEqual(arms["rolling"]["end_wave_index"],index)
                    for epoch in arms.values():
                        self.assertLessEqual(epoch["end_wave_index"],index)
                        self.assertEqual(epoch["training_cursors"][-1]["sequence"],
                            2*(epoch["end_wave_index"]+1))
                        self.assertEqual(epoch["epoch_hash"],_digest(
                            {k:v for k,v in epoch.items() if k!="epoch_hash"}))
                        for state in network.STATES:
                            counts=epoch["training_transition_counts"][state]
                            known=counts["absent"]+counts["present"]
                            self.assertEqual(epoch["probability_present"][state],
                                counts["present"]/known if known>=8 else None)
                    active=arms["drift_triggered"]["epoch_hash"]
                    if last is not None:
                        self.assertEqual(active!=last,index in refits)
                    last=active
                    if index in refits:
                        self.assertEqual(estimate["decision"]["status"],"REFIT")
                        self.assertEqual(arms["drift_triggered"],arms["rolling"])
                    if condition=="observation_loss" and index>=9:
                        self.assertEqual(estimate["decision"]["status"],"KEEP_UNAVAILABLE_SENTINEL")
                    score=next(x for x in row["scores"] if x["forecast_hash"]==forecast["forecast_hash"]
                        and x["horizon"]==h)
                    self.assertEqual(score["target_cursor"]["sequence"],2*(index+h+1))
                    self.assertEqual(score["score_hash"],_digest({k:v for k,v in score.items() if k!="score_hash"}))
                    for arm,model in score["models"].items():
                        self.assertEqual(model["n_planned"],sum(estimate["origin_risk"].values()))
                        for state,stratum in model["strata"].items():
                            probability=arms[arm]["probability_present"][state]
                            counts=score["transition_counts"][state]
                            known=counts["absent"]+counts["present"]
                            self.assertEqual(stratum["n_target_known"],known)
                            self.assertEqual(stratum["n_missing_target"],counts["unknown"])
                            expected_scored=known if probability is not None else 0
                            self.assertEqual(stratum["n_scored"],expected_scored)
                            expected_loss=None if not expected_scored else (
                                counts["absent"]*probability**2+counts["present"]*(1-probability)**2)
                            self.assertEqual(stratum["brier_sum_observed"],expected_loss)
            if condition=="regime_change":
                self.assertTrue(all(x["decision"]["sentinel"]["status"]=="THRESHOLD_CROSSED"
                    for x in row["refits"]))
        self.assertFalse(result["production_model_update"])
        self.assertFalse(result["empirical_accuracy_established"])
        self.assertEqual(result["result_hash"],_digest({k:v for k,v in result.items() if k!="result_hash"}))
        print("NETWORK_ADAPTATION_STUDY_JSON="+json.dumps({
            "plan_hash":frozen["plan_hash"],"report_hash":result["result_hash"],
            "conditions":result["conditions"],
            "replicates":[{k:v for k,v in r.items() if k not in ("forecasts","scores")}
                for r in result["replicates"]]},sort_keys=True),flush=True)


    def test_matched_network_adaptation_window_gap_and_support_sensitivity(self):
        evidence_path=Path(__file__).resolve().parents[1]/(
            "docs/experiments/2026-11-28-llm/native-run-60-network-adaptation.json")
        evidence=json.loads(evidence_path.read_text(encoding="utf-8"))
        self.assertEqual(evidence["head_sha"],"24552cb426d4c0d28ac9a6f2f688f55831ef930b")
        self.assertEqual(evidence["source_run_id"],46322817053)
        policy=evidence["selected_policy"]
        spec=protocol()
        spec["actors"]=[f"p-{i:016x}" for i in range(1,13)]
        spec["retention_until"]=at(160)
        spec["waves"]=[{"wave_id":f"w{i}","time_index":i,"observed_at":at(7*(i+1)),
            "receipt_deadline":at(7*(i+1),2)} for i in range(20)]
        plan=network.freeze_network_forecast_plan(op.freeze_observation_protocol(spec),
            initial_history_waves=6,horizons=[1,2,3])
        monitor=network.freeze_network_monitor_plan(plan,reference_origins=2,rolling_origins=2,
            **policy["thresholds"])
        scenarios=[]
        for name,offset,rate in (("weak",700,.16),("moderate",800,.32)):
            frozen=study.freeze_network_monitor_study(plan,monitor,
                seeds={"stationary":[offset+1,offset+2],"regime_change":[offset+11,offset+12],
                    "observation_loss":[offset+21,offset+22]},change_wave_index=12,
                baseline_flip_rate=.06,regime_phases=[{"phase_id":"changed","flip_rates":[rate]*8}],missing_rows=3)
            scenarios.append({"scenario_id":name,"study":frozen})
        variants=[{"variant_id":name,"rolling_history_waves":window,
            "minimum_refit_gap_waves":gap,"minimum_known_pairs_per_state":support}
            for name,window,gap,support in (("reference",4,2,8),("frequent",4,1,8),
                ("longer_window",6,2,8),("unsupported",4,2,10000))]
        settings={"selected_policy":policy,"excluded_seeds":evidence["declared_prior_seeds"],
            "variants":variants,"reference_variant":"reference"}
        design=sensitivity.freeze_network_adaptation_sensitivity(scenarios,**settings)
        with self.assertRaisesRegex(ValueError,"distinct variant"):
            sensitivity.freeze_network_adaptation_sensitivity(scenarios,
                **{**settings,"variants":variants+[dict(variants[0],variant_id="duplicate")]})
        with self.assertRaisesRegex(ValueError,"distinct scenario"):
            sensitivity.freeze_network_adaptation_sensitivity([scenarios[0],scenarios[0]],**settings)
        forged=deepcopy(design)
        forged["reference_variant"]="frequent"
        with self.assertRaisesRegex(ValueError,"does not replay exactly"):
            sensitivity.run_network_adaptation_sensitivity(forged)
        with patch.object(study,"_run_replication",wraps=study._run_replication) as runs:
            report=sensitivity.run_network_adaptation_sensitivity(design)
        # Four policies share each real committed trajectory and monitor.
        # Do not generate or replay different random outcomes per variant.
        self.assertEqual(runs.call_count,12)
        self.assertEqual(report["trajectory_count"],12)
        self.assertEqual(report["plan_hash"],design["plan_hash"])
        for scenario in report["scenario_results"]:
            self.assertEqual([v["variant_id"] for v in scenario["variants"]],
                [v["variant_id"] for v in variants])
            ref=scenario["variants"][0]["replicates"]
            for variant,settings_row in zip(scenario["variants"],variants):
                rows=variant["replicates"]
                self.assertEqual(len(rows),6)
                self.assertEqual(len({r["final_checkpoint_hash"] for r in rows}),6)
                for row,baseline in zip(rows,ref):
                    self.assertEqual((row["condition"],row["seed"]),(baseline["condition"],baseline["seed"]))
                    for key in ("forecast_plan_hash","monitor_plan_hash","monitor_report_hash",
                            "final_checkpoint_hash","canonical_forecast_hashes","canonical_score_hashes"):
                        self.assertEqual(row[key],baseline[key])
                    self.assertEqual(row["committed_request_count"],40)
                    self.assertEqual(row["forecast_count"],12)
                    self.assertEqual(row["score_count"],36)
                    self.assertEqual([g["horizon"] for g in row["horizons"]],[1,2,3])
                    for group,base_group in zip(row["horizons"],baseline["horizons"]):
                        h=group["horizon"]
                        refits=group["refit_origin_indices"]
                        self.assertEqual(len(refits),group["refit_count"])
                        gap=settings_row["minimum_refit_gap_waves"]
                        self.assertTrue(all(b-a>=gap for a,b in zip([5]+refits,refits)))
                        self.assertEqual(sum(group["decision_counts"].values()),12)
                        self.assertEqual(group["decision_counts"].get("REFIT",0),len(refits))
                        self.assertEqual(group["logical_training_work"]["drift_triggered"]["logical_fit_count"],
                            1+len(refits))
                        self.assertEqual(group["logical_training_work"]["rolling"]["logical_fit_count"],12)
                        self.assertEqual(group["logical_training_work"]["rolling"]["logical_training_endpoint_pairs"],
                            12*(settings_row["rolling_history_waves"]-h))
                        self.assertEqual(group["all_origins"]["origin_count"],12)
                        self.assertEqual(group["late_origins"]["origin_count"],5)
                        if variant["variant_id"]=="unsupported":
                            self.assertFalse(refits)
                            self.assertIsNone(group["all_origins"]["models"]["drift_triggered"]["brier_full_universe"])
                        else:
                            for phase in ("all_origins","late_origins"):
                                for arm in ("fixed","expanding"):
                                    self.assertEqual(group[phase]["models"][arm],base_group[phase]["models"][arm])
                        if row["condition"]=="observation_loss":
                            self.assertTrue(all(i<12 for i in refits))
                            self.assertTrue(all(m["brier_full_universe"] is None
                                for m in group["late_origins"]["models"].values()))
                            self.assertGreater(group["decision_counts"].get("KEEP_UNAVAILABLE_SENTINEL",0),0)
                for condition,summary in variant["conditions"].items():
                    subset=[r for r in rows if r["condition"]==condition]
                    reference=[r for r in ref if r["condition"]==condition]
                    for i,group in enumerate(summary["matched_variant_comparisons"]):
                        for phase in ("all_origins","late_origins"):
                            actual=group["versus_reference"][phase]
                            values=[]
                            for row,other in zip(subset,reference):
                                a=row["horizons"][i][phase]["models"]["drift_triggered"]["brier_full_universe"]
                                b=other["horizons"][i][phase]["models"]["drift_triggered"]["brier_full_universe"]
                                values.append(None if a is None or b is None else a-b)
                            self.assertEqual(actual["n_available"],sum(v is not None for v in values))
                            if any(v is None for v in values):
                                self.assertIsNone(actual["mean_difference"])
                            else:
                                self.assertAlmostEqual(actual["mean_difference"],sum(values)/len(values))
                            self.assertEqual(actual["n_lower"]+actual["n_equal"]+actual["n_higher"],
                                actual["n_available"])
                        self.assertEqual(group["refit_timing"]["total_refits"],
                            sum(r["horizons"][i]["refit_count"] for r in subset))
                        self.assertEqual(group["refit_timing"]["n_postchange_refit"],
                            sum(bool(r["horizons"][i]["postchange_refits"]) for r in subset))
        self.assertFalse(report["policy_selected"])
        self.assertFalse(report["production_model_update"])
        self.assertEqual(report["result_hash"],_digest({k:v for k,v in report.items() if k!="result_hash"}))
        print("NETWORK_ADAPTATION_SENSITIVITY_JSON="+json.dumps({
            "plan_hash":design["plan_hash"],"report_hash":report["result_hash"],
            "scenarios":[{"scenario_id":x["scenario_id"],"regime_phases":x["regime_phases"],
                "variants":[{"variant_id":v["variant_id"],"conditions":v["conditions"]}
                    for v in x["variants"]]} for x in report["scenario_results"]]},sort_keys=True),flush=True)


    def test_gradual_transient_recurrent_regimes_and_phase_matched_adaptation(self):
        evidence_path=Path(__file__).resolve().parents[1]/(
            "docs/experiments/2026-11-28-llm/native-run-61-network-adaptation-sensitivity.json")
        evidence=json.loads(evidence_path.read_text(encoding="utf-8"))
        self.assertEqual(evidence["head_sha"],"d89ae5714531d2dbc2ffe94dd4176b5455fa705b")
        self.assertEqual(evidence["source_run_id"],46325658051)
        policy=evidence["selected_policy"]
        spec=protocol()
        spec["actors"]=[f"p-{i:016x}" for i in range(1,13)]
        spec["retention_until"]=at(160)
        spec["waves"]=[{"wave_id":f"w{i}","time_index":i,"observed_at":at(7*(i+1)),
            "receipt_deadline":at(7*(i+1),2)} for i in range(20)]
        plan=network.freeze_network_forecast_plan(op.freeze_observation_protocol(spec),
            initial_history_waves=5,horizons=[1,2,3])
        monitor=network.freeze_network_monitor_plan(plan,reference_origins=2,rolling_origins=2,
            **policy["thresholds"])
        profiles=[
            ("gradual",900,[{"phase_id":"ramp","flip_rates":[.09,.14,.22,.35]},
                {"phase_id":"plateau","flip_rates":[.35]*5}]),
            ("transient",1000,[{"phase_id":"pulse","flip_rates":[.5]*2},
                {"phase_id":"recovery","flip_rates":[.06]*7}]),
            ("recurring",1100,[{"phase_id":"pulse","flip_rates":[.45]*2},
                {"phase_id":"quiet","flip_rates":[.06]*2},
                {"phase_id":"recur","flip_rates":[.45]*2},
                {"phase_id":"recovery","flip_rates":[.06]*3}])]
        scenarios=[]
        for name,offset,phases in profiles:
            frozen=study.freeze_network_monitor_study(plan,monitor,
                seeds={"stationary":[offset+1,offset+2],"regime_change":[offset+11,offset+12],
                    "observation_loss":[offset+21,offset+22]},change_wave_index=11,
                baseline_flip_rate=.06,regime_phases=phases,missing_rows=3)
            scenarios.append({"scenario_id":name,"study":frozen})
        original=scenarios[0]["study"]
        for invalid in (
                [{"phase_id":"ramp","flip_rates":[.09]*8}],
                [{"phase_id":"prechange","flip_rates":[.2]*9}],
                [{"phase_id":"ramp","flip_rates":[.06,.2]+[.2]*7}],
                [{"phase_id":"ramp","flip_rates":[.06]*9}]):
            with self.subTest(invalid=invalid),self.assertRaises(ValueError):
                study.freeze_network_monitor_study(plan,monitor,seeds=original["seeds"],
                    change_wave_index=11,baseline_flip_rate=.06,regime_phases=invalid,missing_rows=3)
        variants=[{"variant_id":name,"rolling_history_waves":4,
            "minimum_refit_gap_waves":gap,"minimum_known_pairs_per_state":8}
            for name,gap in (("reference",2),("frequent",1))]
        design=sensitivity.freeze_network_adaptation_sensitivity(scenarios,selected_policy=policy,
            excluded_seeds=evidence["declared_prior_seeds"],variants=variants,reference_variant="reference")
        self.assertEqual(design["trajectory_count"],18)
        # Independent oracle for paired direction flips, checking the actual
        # committed deadline endpoints, not merely the declared schedule.
        # Null/loss conditions intentionally retain the baseline latent rate.
        original_run=study._run_replication
        checked=[]
        def verify_run(frozen,condition,seed,path,*,on_deadline):
            rng=Random(seed)
            for _ in range(12*11):
                rng.random()
            change=frozen["change_wave_index"]
            baseline=frozen["baseline_flip_rate"]
            schedule=[p for phase in frozen["regime_phases"] for p in phase["flip_rates"]]
            def verify_deadline(forecast_plan,cursors,history,forecasts,scores,monitor_report):
                i=len(cursors)-1
                if i:
                    probability=schedule[i-change] if condition=="regime_change" and i>=change else baseline
                    shock=probability+(rng.random()-.5)*min(probability,1-probability)
                    expected=2*sum(rng.random()<shock for _ in range(66))
                    before=history[i-1][0]
                    after=history[i][0]
                    if condition!="observation_loss" or i<change:
                        actual=sum((a[1]^b[1]).bit_count() for a,b in zip(before.masks,after.masks))
                        self.assertEqual(actual,expected)
                        checked.append((seed,i))
                on_deadline(forecast_plan,cursors,history,forecasts,scores,monitor_report)
            return original_run(frozen,condition,seed,path,on_deadline=verify_deadline)
        with patch.object(study,"_run_replication",side_effect=verify_run) as runs:
            report=sensitivity.run_network_adaptation_sensitivity(design)
        self.assertEqual(runs.call_count,18)
        self.assertEqual(len(checked),18*19-6*9)
        for scenario,registered in zip(report["scenario_results"],scenarios):
            self.assertEqual(scenario["regime_phases"],registered["study"]["regime_phases"])
            ranges=scenario["phase_ranges"]
            self.assertEqual([(r["start_wave_index"],r["stop_wave_index"]) for r in ranges],
                [(0,11)]+[(11+sum(len(p["flip_rates"]) for p in registered["study"]["regime_phases"][:j]),
                    11+sum(len(p["flip_rates"]) for p in registered["study"]["regime_phases"][:j+1]))
                    for j in range(len(registered["study"]["regime_phases"]))])
            reference=scenario["variants"][0]["replicates"]
            for variant in scenario["variants"]:
                for row,base in zip(variant["replicates"],reference):
                    self.assertEqual(row["final_checkpoint_hash"],base["final_checkpoint_hash"])
                    self.assertEqual(row["canonical_score_hashes"],base["canonical_score_hashes"])
                    self.assertEqual(row["committed_request_count"],40)
                    self.assertEqual(row["forecast_count"],13)
                    self.assertEqual(row["score_count"],39)
                    for group in row["horizons"]:
                        h=group["horizon"]
                        all_origins=[f"w{i}" for i in range(4,17)]
                        expected={r["phase_id"]:[] for r in ranges}
                        expected["boundary_crossing"]=[]
                        for i in range(4,17):
                            membership=[r["phase_id"] for r in ranges
                                if r["start_wave_index"]<=i+1 and i+h<r["stop_wave_index"]]
                            self.assertLessEqual(len(membership),1)
                            expected[membership[0] if membership else "boundary_crossing"].append(f"w{i}")
                        actual={r["phase_id"]:r["origins"] for r in group["phase_evaluation"]}
                        self.assertEqual(actual,expected)
                        self.assertEqual(sorted(o for members in actual.values() for o in members),sorted(all_origins))
                        self.assertEqual(sum(r["metrics"]["origin_count"] for r in group["phase_evaluation"]),13)
                        for entry in group["phase_evaluation"]:
                            count=len(entry["origins"])
                            metrics=entry["metrics"]
                            self.assertEqual(metrics["origin_count"],count)
                            for arm in adaptation.ARMS:
                                model=metrics["models"][arm]
                                self.assertEqual(model["n_universe_dyads"],count*132)
                                if not count:
                                    self.assertIsNone(model["brier_full_universe"])
                        timing=group["phase_refit_timing"]
                        self.assertEqual(sum(r["issued_origin_count"] for r in timing),13)
                        self.assertEqual(sum(r["refit_count"] for r in timing),group["refit_count"])
                        self.assertEqual([i for r in timing for i in r["refit_origin_indices"]],
                            group["refit_origin_indices"])
                        for entry in timing:
                            start,stop=entry["start_wave_index"],entry["stop_wave_index"]
                            self.assertTrue(all(start<=i<stop for i in entry["refit_origin_indices"]))
                            self.assertLessEqual(entry["active_epoch_predates_phase_count"],entry["issued_origin_count"])
                        if row["condition"]=="observation_loss":
                            self.assertTrue(all(i<11 for i in group["refit_origin_indices"]))
                        else:
                            for arm in adaptation.ARMS:
                                phase_rows=[p["metrics"]["models"][arm] for p in group["phase_evaluation"]
                                    if p["origins"]]
                                self.assertTrue(all(p["brier_full_universe"] is not None for p in phase_rows))
                                expected_brier=sum(p["brier_full_universe"]*p["n_universe_dyads"]
                                    for p in phase_rows)/(13*132)
                                self.assertAlmostEqual(expected_brier,
                                    group["all_origins"]["models"][arm]["brier_full_universe"])
                        if scenario["scenario_id"]=="transient" and h==3:
                            self.assertEqual(expected["pulse"],[])
                            self.assertEqual(len(expected["recovery"]),5)
                for condition,summary in variant["conditions"].items():
                    rows=[r for r in variant["replicates"] if r["condition"]==condition]
                    base_rows=[r for r in reference if r["condition"]==condition]
                    for index,group in enumerate(summary["matched_variant_comparisons"]):
                        for phase_index,phase in enumerate(group["phase_evaluation"]):
                            pairs=[]
                            for row,base in zip(rows,base_rows):
                                a=row["horizons"][index]["phase_evaluation"][phase_index]["metrics"]["models"]["drift_triggered"]["brier_full_universe"]
                                b=base["horizons"][index]["phase_evaluation"][phase_index]["metrics"]["models"]["drift_triggered"]["brier_full_universe"]
                                pairs.append(None if a is None or b is None else a-b)
                            delta=phase["versus_reference"]
                            self.assertEqual(delta["n_available"],sum(p is not None for p in pairs))
                            if any(p is None for p in pairs):
                                self.assertIsNone(delta["mean_difference"])
                            else:
                                self.assertAlmostEqual(delta["mean_difference"],sum(pairs)/len(pairs))
        self.assertFalse(report["policy_selected"])
        self.assertFalse(report["production_model_update"])
        self.assertEqual(report["result_hash"],_digest({k:v for k,v in report.items() if k!="result_hash"}))
        print("NETWORK_ADAPTATION_PHASES_JSON="+json.dumps({
            "plan_hash":design["plan_hash"],"report_hash":report["result_hash"],
            "scenarios":[{"scenario_id":x["scenario_id"],"phase_ranges":x["phase_ranges"],
                "variants":[{"variant_id":v["variant_id"],"conditions":v["conditions"]}
                    for v in x["variants"]]} for x in report["scenario_results"]]},sort_keys=True),flush=True)

    def test_prospective_archived_epoch_recovery_and_matched_future_scores(self):
        evidence_path=Path(__file__).resolve().parents[1]/(
            "docs/experiments/2026-11-28-llm/native-run-62-network-adaptation-phases.json")
        evidence=json.loads(evidence_path.read_text(encoding="utf-8"))
        self.assertEqual(evidence["head_sha"],"3c3ec7b74239158045d4a6f3d9a92786bce4008c")
        self.assertEqual(evidence["source_run_id"],46326910297)
        self.assertEqual(evidence["report_hash"],
            "sha256:a2f079ec37c9ba06483c9f70c6bae5a3d5509405762de8d67b2030d6eaca7bf6")
        policy=evidence["selected_policy"]
        spec=protocol()
        spec["actors"]=[f"p-{i:016x}" for i in range(1,13)]
        spec["retention_until"]=at(160)
        spec["waves"]=[{"wave_id":f"w{i}","time_index":i,"observed_at":at(7*(i+1)),
            "receipt_deadline":at(7*(i+1),2)} for i in range(20)]
        plan=network.freeze_network_forecast_plan(op.freeze_observation_protocol(spec),
            initial_history_waves=4,horizons=[1,2,3])
        monitor=network.freeze_network_monitor_plan(plan,reference_origins=2,rolling_origins=2,
            **policy["thresholds"])
        profiles=[
            ("transient",1200,[{"phase_id":"pulse","flip_rates":[.55]*2},
                {"phase_id":"recovery","flip_rates":[.06]*8}]),
            ("recurring",1300,[{"phase_id":"pulse","flip_rates":[.5]*2},
                {"phase_id":"quiet","flip_rates":[.06]*3},
                {"phase_id":"recur","flip_rates":[.5]*2},
                {"phase_id":"recovery","flip_rates":[.06]*3}])]
        scenarios=[]
        for name,offset,phases in profiles:
            frozen=study.freeze_network_monitor_study(plan,monitor,
                seeds={"stationary":[offset+1,offset+2],"regime_change":[offset+11,offset+12],
                    "observation_loss":[offset+21,offset+22]},change_wave_index=10,
                baseline_flip_rate=.06,regime_phases=phases,missing_rows=3)
            base=adaptation.freeze_network_adaptation_study(frozen,selected_policy=policy,
                excluded_seeds=evidence["declared_prior_seeds"],rolling_history_waves=4,
                minimum_known_pairs_per_state=8,minimum_refit_gap_waves=2)
            scenarios.append({"scenario_id":name,"adaptation_plan":base})
        settings={"shadow_origins":2,"minimum_brier_gain":.01,"archive_capacity":3}
        design=recovery.freeze_network_recovery_study(scenarios,**settings)
        self.assertEqual(design["trajectory_count"],12)
        for invalid in ({"shadow_origins":1},{"archive_capacity":1},{"minimum_brier_gain":0}):
            with self.subTest(invalid=invalid),self.assertRaises(ValueError):
                recovery.freeze_network_recovery_study(scenarios,**(settings|invalid))
        with self.assertRaisesRegex(ValueError,"distinct recovery"):
            recovery.freeze_network_recovery_study([scenarios[0],scenarios[0]],**settings)
        tampered=deepcopy(design)
        tampered["archive_capacity"]=4
        with self.assertRaisesRegex(ValueError,"does not replay exactly"):
            recovery.run_network_recovery_study(tampered)
        with patch.object(study,"_run_replication",wraps=study._run_replication) as runs:
            report=recovery.run_network_recovery_study(design)
        self.assertEqual(runs.call_count,12)
        self.assertEqual(report["plan_hash"],design["plan_hash"])
        reuse_count=0
        eviction_count=0
        for scenario in report["scenarios"]:
            for row in scenario["replicates"]:
                self.assertEqual(row["committed_request_count"],40)
                self.assertEqual(len(row["forecasts"]),14)
                self.assertEqual(len(row["scores"]),42)
                issued={f["origin_wave_index"]:f for f in row["forecasts"]}
                self.assertEqual(list(issued),list(range(3,17)))
                shadow={(s["horizon"],s["shadow_evaluation"]["origin_wave_index"]):s
                    for s in row["scores"]}
                self.assertEqual(len(shadow),42)
                for h,group in zip((1,2,3),row["horizons"]):
                    previous={}
                    previous_active=None
                    initial=None
                    last_switch=None
                    refits,reuses=[],[]
                    all_epochs={}
                    for i,f in issued.items():
                        estimate=next(e for e in f["horizons"] if e["horizon"]==h)
                        saved=estimate["recovery"]
                        decision=saved["decision"]
                        archive={e["epoch_hash"]:e for e in saved["shadow_epochs"]}
                        active=estimate["arms"]["recovery_aware"]["epoch_hash"]
                        self.assertEqual(saved["recovery_plan_hash"],design["plan_hash"])
                        self.assertEqual(f["forecast_hash"],_digest({k:v for k,v in f.items()
                            if k!="forecast_hash"}))
                        self.assertEqual(saved["active_epoch"],estimate["arms"]["recovery_aware"])
                        self.assertEqual(active,decision["selected_epoch_hash"])
                        self.assertEqual(decision["previous_epoch_hash"],previous_active)
                        self.assertLessEqual(len(archive),settings["archive_capacity"])
                        self.assertIn(active,archive)
                        for key,epoch in archive.items():
                            self.assertLessEqual(epoch["end_wave_index"],i)
                            self.assertEqual(epoch["horizon"],h)
                            self.assertEqual(key,_digest({k:v for k,v in epoch.items() if k!="epoch_hash"}))
                            if key in all_epochs:
                                self.assertEqual(epoch,all_epochs[key])
                            else:
                                self.assertEqual(epoch["end_wave_index"],i)
                                all_epochs[key]=epoch
                        comparison=decision["comparison"]
                        if comparison is not None:
                            indices=list(range(i-h-1,i-h+1))
                            self.assertEqual(comparison["origin_wave_indices"],indices)
                            self.assertEqual(set(comparison["candidates"]),set(previous))
                            evidence_rows=[shadow.get((h,j)) for j in indices]
                            evidence_rows=[None if s is None else s["shadow_evaluation"]
                                for s in evidence_rows]
                            ready=all(s is not None for s in evidence_rows)
                            if ready:
                                self.assertEqual(evidence_rows[-1]["target_cursor"],f["issuance_head"])
                            self.assertEqual(comparison["complete_scheduled_window"],ready)
                            expected=[None if s is None else {k:s[k] for k in
                                ("origin_wave_index","target_cursor","shadow_score_hash")}
                                for s in evidence_rows]
                            self.assertEqual(comparison["evidence"],expected)
                            for key,value in comparison["candidates"].items():
                                losses=[s["candidates"].get(key,{}).get("brier_full_universe")
                                    for s in evidence_rows if s is not None]
                                losses=[v for v in losses if v is not None]
                                self.assertEqual(value["n_required"],2)
                                self.assertEqual(value["n_available"],len(losses))
                                if ready and len(losses)==2:
                                    self.assertAlmostEqual(value["brier_full_universe"],sum(losses)/2)
                                else:
                                    self.assertIsNone(value["brier_full_universe"])
                        status=decision["status"]
                        if i==3:
                            self.assertEqual(status,"INITIALIZE")
                            initial=active
                            self.assertEqual(set(archive),{initial})
                            last_switch=i
                        else:
                            self.assertIn(initial,archive)
                            if status in ("REFIT","REUSE_ARCHIVED_EPOCH"):
                                self.assertGreaterEqual(i-last_switch,2)
                                last_switch=i
                                self.assertTrue(comparison["complete_scheduled_window"])
                                old_loss=comparison["candidates"][previous_active]["brier_full_universe"]
                                self.assertIsNotNone(old_loss)
                                self.assertNotEqual(active,previous_active)
                                self.assertTrue(estimate["arms"]["rolling"]["complete_training_history"])
                                self.assertIn(decision["sentinel"]["status"],
                                    ("WITHIN_THRESHOLD","THRESHOLD_CROSSED"))
                                candidates=comparison["candidates"]
                                eligible=[(v["brier_full_universe"],previous[key]["end_wave_index"],key)
                                    for key,v in candidates.items() if key!=previous_active
                                    and v["brier_full_universe"] is not None
                                    and old_loss-v["brier_full_universe"]>=.01]
                                if status=="REFIT":
                                    self.assertFalse(eligible)
                                    self.assertEqual(decision["sentinel"]["status"],"THRESHOLD_CROSSED")
                                    self.assertEqual(archive[active],estimate["arms"]["rolling"])
                                    self.assertNotIn(active,previous)
                                    refits.append(i)
                                    expected=set(previous)|{active}
                                    evicted=decision["evicted_epoch_hash"]
                                    if len(expected)>3:
                                        expected_evicted=min((k for k in previous if k!=initial),
                                            key=lambda k:(previous[k]["end_wave_index"],k))
                                        self.assertEqual(evicted,expected_evicted)
                                        expected.remove(evicted)
                                        eviction_count+=1
                                    else:
                                        self.assertIsNone(evicted)
                                    self.assertEqual(set(archive),expected)
                                else:
                                    self.assertTrue(eligible)
                                    self.assertEqual(active,min(eligible)[2])
                                    self.assertEqual(archive,previous)
                                    self.assertLess(archive[active]["end_wave_index"],i)
                                    self.assertIsNone(decision["evicted_epoch_hash"])
                                    reuses.append(i)
                                    reuse_count+=1
                            else:
                                self.assertEqual(active,previous_active)
                                self.assertEqual(archive,previous)
                                self.assertIsNone(decision["evicted_epoch_hash"])
                        previous=archive
                        previous_active=active
                        score=shadow[h,i]
                        actual=score["shadow_evaluation"]
                        self.assertEqual(actual["forecast_hash"],f["forecast_hash"])
                        self.assertEqual(actual["target_cursor"],score["target_cursor"])
                        self.assertEqual(actual["shadow_score_hash"],_digest({k:v for k,v in actual.items()
                            if k!="shadow_score_hash"}))
                        self.assertEqual(score["score_hash"],_digest({k:v for k,v in score.items()
                            if k!="score_hash"}))
                        if i+h in issued:
                            self.assertEqual(actual["target_cursor"],issued[i+h]["issuance_head"])
                        self.assertEqual(set(actual["candidates"]),set(archive))
                        # Independently recompute each shadow from its issued
                        # probabilities and the actual future canonical counts.
                        for key,epoch in archive.items():
                            planned=sum(estimate["origin_risk"].values())
                            known=0
                            loss=0.0
                            for state,count in estimate["origin_risk"].items():
                                p=epoch["probability_present"][state]
                                cells=score["transition_counts"][state]
                                self.assertEqual(sum(cells.values()),count)
                                if p is not None:
                                    known+=cells["absent"]+cells["present"]
                                    loss+=cells["absent"]*p*p+cells["present"]*(1-p)**2
                            item=actual["candidates"][key]
                            self.assertEqual(item["n_planned"],planned)
                            self.assertEqual(item["n_scored"],known)
                            if known==planned==132:
                                self.assertAlmostEqual(item["brier_full_universe"],loss/132)
                            else:
                                self.assertIsNone(item["brier_full_universe"])
                        deployed=score["models"]["recovery_aware"]
                        expected=deployed["brier_complete"] if deployed["n_planned"]==132 else None
                        self.assertEqual(actual["candidates"][active]["brier_full_universe"],expected)
                    actions=next(a for a in row["recovery_actions"] if a["horizon"]==h)
                    self.assertEqual(actions["n_refits"],len(refits))
                    self.assertEqual(actions["n_reuses"],len(reuses))
                    self.assertEqual(sum(a["n_refits"] for a in actions["phase_actions"]),len(refits))
                    self.assertEqual(sum(a["n_reuses"] for a in actions["phase_actions"]),len(reuses))
                    self.assertEqual(group["logical_training_work"]["recovery_aware"]["logical_fit_count"],
                        1+len(refits))
                    self.assertEqual(len(all_epochs),1+len(refits))
                    if row["condition"]=="observation_loss":
                        self.assertTrue(all(i<10 for i in refits+reuses))
                        self.assertIsNone(group["late_origins"]["models"]["recovery_aware"]["brier_full_universe"])
                    elif row["condition"]=="regime_change" and h==1:
                        self.assertIn(14,reuses)
                        restored=next(e for e in issued[14]["horizons"] if e["horizon"]==h)
                        self.assertEqual(restored["arms"]["recovery_aware"]["epoch_hash"],initial)
                        if scenario["scenario_id"]=="recurring":
                            self.assertIn(16,reuses)
                            restored=next(e for e in issued[16]["horizons"] if e["horizon"]==h)
                            self.assertNotEqual(restored["arms"]["recovery_aware"]["epoch_hash"],initial)
                for h,group in zip((1,2,3),row["horizons"]):
                    self.assertEqual(group["all_origins"]["origin_count"],14)
                    self.assertEqual(sum(p["metrics"]["origin_count"] for p in group["phase_evaluation"]),14)
            for condition,summary in scenario["conditions"].items():
                rows=[r for r in scenario["replicates"] if r["condition"]==condition]
                for i,g in enumerate(summary["horizons"]):
                    for j,p in enumerate(g["phase_comparisons"]):
                        values=[r["horizons"][i]["phase_evaluation"][j]["metrics"][
                            "paired_brier_differences"]["recovery_aware_minus_drift_triggered"] for r in rows]
                        actual=p["recovery_minus_drift_triggered"]
                        self.assertEqual(actual["n_available"],sum(v is not None for v in values))
                        if any(v is None for v in values):
                            self.assertIsNone(actual["mean_difference"])
                        else:
                            self.assertAlmostEqual(actual["mean_difference"],sum(values)/len(values))
        self.assertGreaterEqual(reuse_count,6)
        self.assertGreaterEqual(eviction_count,1)
        self.assertFalse(report["policy_selected"])
        self.assertFalse(report["production_model_update"])
        self.assertEqual(report["result_hash"],_digest({k:v for k,v in report.items() if k!="result_hash"}))
        print("NETWORK_RECOVERY_JSON="+json.dumps({
            "plan_hash":design["plan_hash"],"report_hash":report["result_hash"],
            "scenarios":[{"scenario_id":s["scenario_id"],"phase_ranges":s["phase_ranges"],
                "conditions":s["conditions"]} for s in report["scenarios"]]},sort_keys=True),flush=True)

    def test_recovery_policy_calibration_then_untouched_holdout(self):
        evidence_path=Path(__file__).resolve().parents[1]/(
            "docs/experiments/2026-11-28-llm/native-run-64-network-recovery.json")
        evidence=json.loads(evidence_path.read_text(encoding="utf-8"))
        self.assertEqual(evidence["head_sha"],"60ed8b998de03dd10c0cbb95b3f52b799c5781e0")
        self.assertEqual(evidence["source_run_id"],46329547111)
        self.assertEqual(evidence["report_hash"],
            "sha256:5abca8181fe3422e092d550e8eecd99f90d0e617cde9d374cb35767172df9328")
        policy=evidence["selected_policy"]
        spec=protocol()
        spec["actors"]=[f"p-{i:016x}" for i in range(1,13)]
        spec["retention_until"]=at(160)
        spec["waves"]=[{"wave_id":f"w{i}","time_index":i,"observed_at":at(7*(i+1)),
            "receipt_deadline":at(7*(i+1),2)} for i in range(20)]
        forecast_plan=network.freeze_network_forecast_plan(op.freeze_observation_protocol(spec),
            initial_history_waves=4,horizons=[1,2,3])
        monitor=network.freeze_network_monitor_plan(forecast_plan,reference_origins=2,rolling_origins=2,
            **policy["thresholds"])
        calibration_profiles=[
            ("transient",1400,[{"phase_id":"pulse","flip_rates":[.45]*2},
                {"phase_id":"recovery","flip_rates":[.06]*8}]),
            ("recurring",1500,[{"phase_id":"pulse","flip_rates":[.45]*2},
                {"phase_id":"quiet","flip_rates":[.06]*3},
                {"phase_id":"recur","flip_rates":[.45]*2},
                {"phase_id":"recovery","flip_rates":[.06]*3}])]
        holdout_profiles=[
            ("transient",1600,[{"phase_id":"pulse","flip_rates":[.35]*3},
                {"phase_id":"recovery","flip_rates":[.06]*7}]),
            ("recurring",1700,[{"phase_id":"pulse","flip_rates":[.40]*2},
                {"phase_id":"quiet","flip_rates":[.06]*3},
                {"phase_id":"recur","flip_rates":[.35]},
                {"phase_id":"recovery","flip_rates":[.06]*4}])]
        def scenarios(profiles):
            rows=[]
            for name,offset,phases in profiles:
                frozen=study.freeze_network_monitor_study(forecast_plan,monitor,
                    seeds={"stationary":[offset+1,offset+2],"regime_change":[offset+11,offset+12],
                        "observation_loss":[offset+21,offset+22]},change_wave_index=10,
                    baseline_flip_rate=.06,regime_phases=phases,missing_rows=3)
                base=adaptation.freeze_network_adaptation_study(frozen,selected_policy=policy,
                    excluded_seeds=evidence["declared_prior_seeds"],rolling_history_waves=4,
                    minimum_known_pairs_per_state=8,minimum_refit_gap_waves=2)
                rows.append({"scenario_id":name,"adaptation_plan":base})
            return rows
        train=scenarios(calibration_profiles)
        held=scenarios(holdout_profiles)
        candidates=[{"candidate_id":name,"shadow_origins":window,
            "minimum_brier_gain":margin,"archive_capacity":capacity}
            for name,window,margin,capacity in (("compact",2,.01,2),("reference",2,.01,3),
                ("cautious",3,.03,3))]
        gates={"maximum_recovery_brier_excess":.35,"maximum_all_origin_brier_excess":.2,
            "maximum_null_switches":6,"maximum_shadow_scores_per_origin":2.5}
        design=recovery_calibration.freeze_network_recovery_calibration(train,held,
            candidates=candidates,**gates)
        self.assertEqual(design["calibration_trajectory_count"],12)
        self.assertEqual(design["holdout_trajectory_count"],12)
        with self.assertRaisesRegex(ValueError,"disjoint"):
            recovery_calibration.freeze_network_recovery_calibration(train,train,candidates=candidates,**gates)
        with self.assertRaisesRegex(ValueError,"distinct recovery candidate"):
            recovery_calibration.freeze_network_recovery_calibration(train,held,
                candidates=candidates+[dict(candidates[0],candidate_id="duplicate")],**gates)
        tampered=deepcopy(design)
        tampered["maximum_null_switches"]=1
        with self.assertRaisesRegex(ValueError,"does not replay exactly"):
            recovery_calibration.run_network_recovery_calibration(tampered)
        # Inspect the actual shared receipt runner and keep the two completed
        # raw reports for independent metric and gate reconstruction below.
        original=recovery._run_recovery_studies
        actual=[]
        def execute(registered):
            rows=original(registered)
            actual.append((deepcopy(registered),rows))
            return rows
        with (patch.object(recovery,"_run_recovery_studies",side_effect=execute) as executions,
                patch.object(study,"_run_replication",wraps=study._run_replication) as runs):
            result=recovery_calibration.run_network_recovery_calibration(design)
        self.assertEqual(executions.call_count,2)
        self.assertEqual(runs.call_count,24)
        self.assertEqual(list(actual[0][0]),[c["candidate_id"] for c in candidates])
        self.assertTrue(all(p["scenarios"]==train for p in actual[0][0].values()))
        chosen=result["selected_policy"]
        self.assertIsNotNone(chosen)
        name=chosen["candidate_id"]
        self.assertEqual(list(actual[1][0]),[name])
        self.assertEqual(actual[1][0][name]["scenarios"],held)
        self.assertEqual(chosen["holdout_plan_hash"],actual[1][0][name]["plan_hash"])
        self.assertEqual(chosen["policy_hash"],_digest({k:v for k,v in chosen.items() if k!="policy_hash"}))
        self.assertEqual(chosen["calibration_report_hash"],actual[0][1][name]["result_hash"])
        def check_metrics(entry,raw):
            metrics=entry["metrics"]
            self.assertEqual(metrics["source_report_hash"],raw["result_hash"])
            self.assertEqual(metrics["source_plan_hash"],raw["plan_hash"])
            self.assertEqual(metrics["trajectory_count"],12)
            recovery_means,all_means,null_counts,loss_counts,work=[],[],[],[],[]
            for compact,source in zip(metrics["scenarios"],raw["scenarios"]):
                change=source["phase_ranges"][0]["stop_wave_index"]
                return_names={p["phase_id"] for p in source["phase_ranges"]
                    if p["phase_id"]!="prechange" and p["rate_kind"]=="BASELINE_RATE"}
                self.assertEqual(len(compact["replicates"]),6)
                for row,original_row in zip(compact["replicates"],source["replicates"]):
                    self.assertEqual(row["seed"],original_row["seed"])
                    self.assertEqual(row["final_checkpoint_hash"],original_row["final_checkpoint_hash"])
                    self.assertEqual(row["committed_request_count"],40)
                    self.assertEqual(row["canonical_forecast_hashes"],
                        [f["canonical_forecast_hash"] for f in original_row["forecasts"]])
                    self.assertEqual(row["canonical_score_hashes"],
                        [s["canonical_score_hash"] for s in original_row["scores"]])
                    for group,base,actions in zip(row["horizons"],original_row["horizons"],
                            original_row["recovery_actions"]):
                        h=group["horizon"]
                        scores=[s["shadow_evaluation"] for s in original_row["scores"] if s["horizon"]==h]
                        count=sum(len(s["candidates"]) for s in scores)
                        self.assertEqual(len(scores),14)
                        self.assertEqual(group["work"]["shadow_candidate_scores"],count)
                        self.assertEqual(group["work"]["additional_inactive_candidate_scores"],count-14)
                        self.assertEqual(group["work"]["shadow_scored_dyads"],
                            sum(v["n_scored"] for s in scores for v in s["candidates"].values()))
                        self.assertEqual(group["work"]["mean_shadow_candidate_scores_per_origin"],count/14)
                        self.assertLessEqual(group["work"]["peak_scored_archive_size"],
                            entry["settings"]["archive_capacity"])
                        work.append(count/14)
                        switches=[a for a in actions["decisions"] if a["status"] in
                            ("REFIT","REUSE_ARCHIVED_EPOCH")]
                        null=sum(row["condition"]=="stationary" or a["origin_wave_index"]<change
                            for a in switches)
                        loss=sum(row["condition"]=="observation_loss" and a["origin_wave_index"]>=change
                            for a in switches)
                        self.assertEqual(group["null_switches"],null)
                        self.assertEqual(group["post_loss_switches"],loss)
                        null_counts.append(null)
                        loss_counts.append(loss)
                        phases=[p for p in base["phase_evaluation"]
                            if p["phase_id"] in return_names and p["origins"]]
                        n=sum(len(p["origins"]) for p in phases)
                        values=[(len(p["origins"]),p["metrics"]["paired_brier_differences"][
                            "recovery_aware_minus_drift_triggered"]) for p in phases]
                        expected=None if not n or any(v is None for _,v in values) else (
                            sum(k*v for k,v in values)/n)
                        returned=group["baseline_return_targets"]
                        self.assertEqual(returned["origin_count"],n)
                        self.assertEqual(returned["n_universe_dyads"],132*n)
                        if expected is None:
                            self.assertIsNone(returned["brier_difference"])
                        else:
                            self.assertAlmostEqual(returned["brier_difference"],expected)
                        if row["condition"]=="observation_loss":
                            self.assertIsNone(returned["brier_difference"])
                for condition in compact["conditions"]:
                    kind=condition["condition"]
                    members=[r for r in compact["replicates"] if r["condition"]==kind]
                    for i,group in enumerate(condition["horizons"]):
                        items=[r["horizons"][i] for r in members]
                        for key,values in (("all_origins",[x["all_origin_brier_difference"] for x in items]),
                                ("baseline_return_targets",[x["baseline_return_targets"]["brier_difference"]
                                    for x in items])):
                            expected=None if any(v is None for v in values) else sum(values)/len(values)
                            self.assertEqual(group[key]["n_available"],sum(v is not None for v in values))
                            if expected is None:
                                self.assertIsNone(group[key]["mean_difference"])
                            else:
                                self.assertAlmostEqual(group[key]["mean_difference"],expected)
                        if kind!="observation_loss":
                            all_means.append(group["all_origins"]["mean_difference"])
                        if kind=="regime_change":
                            recovery_means.append(group["baseline_return_targets"]["mean_difference"])
            self.assertAlmostEqual(metrics["worst_recovery_brier_excess"],max(recovery_means))
            self.assertAlmostEqual(metrics["worst_all_origin_brier_excess"],max(all_means))
            self.assertEqual(metrics["worst_null_switches"],max(null_counts))
            self.assertEqual(metrics["total_post_loss_switches"],sum(loss_counts))
            self.assertEqual(metrics["worst_shadow_scores_per_origin"],max(work))
            expected_gates={"maximum_recovery_brier_excess":max(recovery_means)<=.35,
                "maximum_all_origin_brier_excess":max(all_means)<=.2,
                "maximum_null_switches":max(null_counts)<=6,
                "maximum_shadow_scores_per_origin":max(work)<=2.5,
                "zero_post_loss_switches":sum(loss_counts)==0}
            self.assertEqual(entry["gates"],expected_gates)
            self.assertEqual(entry["eligible"],all(expected_gates.values()))
        rows=result["calibration_candidates"]
        reference=rows[0]["metrics"]["scenarios"]
        for row in rows:
            check_metrics(row,actual[0][1][row["candidate_id"]])
            for scenario,other in zip(row["metrics"]["scenarios"],reference):
                for replicate,baseline in zip(scenario["replicates"],other["replicates"]):
                    for key in ("final_checkpoint_hash","canonical_forecast_hashes",
                            "canonical_score_hashes","monitor_report_hash"):
                        self.assertEqual(replicate[key],baseline[key])
        def rank(row):
            metrics=row["metrics"]
            return (metrics["worst_recovery_brier_excess"],metrics["worst_all_origin_brier_excess"],
                metrics["worst_shadow_scores_per_origin"],metrics["worst_null_switches"],row["candidate_id"])
        self.assertEqual(name,min((r for r in rows if r["eligible"]),key=rank)["candidate_id"])
        validation=result["holdout_validation"]
        check_metrics(validation,actual[1][1][name])
        self.assertEqual(validation["candidate_id"],name)
        self.assertEqual(validation["settings"],chosen["settings"])
        self.assertEqual(result["status"],"HELDOUT_GATES_MET" if validation["eligible"]
            else "HELDOUT_GATES_NOT_MET")
        train_hashes={r["final_checkpoint_hash"] for scenario in reference for r in scenario["replicates"]}
        held_hashes={r["final_checkpoint_hash"] for scenario in validation["metrics"]["scenarios"]
            for r in scenario["replicates"]}
        self.assertFalse(train_hashes&held_hashes)
        # Impossible acceptance ceiling: reuse the real matched calibration
        # reports and prove that the holdout runner is never called.
        refused=recovery_calibration.freeze_network_recovery_calibration(train,held,
            candidates=candidates,**(gates|{"maximum_recovery_brier_excess":-1.0}))
        with patch.object(recovery,"_run_recovery_studies",return_value=actual[0][1]) as blocked:
            failure=recovery_calibration.run_network_recovery_calibration(refused)
        blocked.assert_called_once_with(actual[0][0])
        self.assertEqual(failure["status"],"NO_ELIGIBLE_POLICY")
        self.assertIsNone(failure["selected_policy"])
        self.assertIsNone(failure["holdout_validation"])
        self.assertFalse(result["holdout_used_for_selection"])
        self.assertFalse(result["thresholds_reselected_after_holdout"])
        self.assertFalse(result["production_model_update"])
        self.assertEqual(result["result_hash"],_digest({k:v for k,v in result.items() if k!="result_hash"}))
        def compact_candidate(row):
            return {"candidate_id":row["candidate_id"],"settings":row["settings"],
                "eligible":row["eligible"],"gates":row["gates"],
                "metrics":{k:v for k,v in row["metrics"].items() if k!="scenarios"},
                "scenarios":[{k:v for k,v in scenario.items() if k!="replicates"}
                    for scenario in row["metrics"]["scenarios"]]}
        print("NETWORK_RECOVERY_CALIBRATION_JSON="+json.dumps({
            "plan_hash":design["plan_hash"],"report_hash":result["result_hash"],
            "policy":chosen,"status":result["status"],
            "calibration_candidates":[compact_candidate(r) for r in rows],
            "holdout_validation":compact_candidate(validation)},sort_keys=True),flush=True)

    def test_live_model_lifecycle_exact_head_missed_origin_update_and_withdrawal(self):
        evidence_path=Path(__file__).resolve().parents[1]/(
            "docs/experiments/2026-11-28-llm/native-run-65-network-recovery-calibration.json")
        evidence=json.loads(evidence_path.read_text(encoding="utf-8"))
        self.assertEqual(evidence["head_sha"],"e9bde8b97cb119b40deda7e1a3728c01e5dc225f")
        self.assertEqual(evidence["source_run_id"],46331009176)
        self.assertEqual(evidence["status"],"HELDOUT_GATES_MET")
        self.assertEqual(evidence["selected_recovery_policy"]["candidate_id"],"compact")
        spec=protocol()
        spec["retention_until"]=at(120)
        spec["waves"]=[{"wave_id":f"w{i}","time_index":i,"observed_at":at(7*(i+1)),
            "receipt_deadline":at(7*(i+1),2)} for i in range(8)]
        frozen=op.freeze_observation_protocol(spec)
        plan=network.freeze_network_forecast_plan(frozen,initial_history_waves=3,horizons=[1])
        monitor=network.freeze_network_monitor_plan(plan,reference_origins=2,rolling_origins=2,
            **evidence["selected_monitor_policy"]["thresholds"])
        settings={"monitor_policy":evidence["selected_monitor_policy"],
            "recovery_policy":evidence["selected_recovery_policy"],
            "authorization_ref":"synthetic-live-native-6a","rolling_history_waves":3,
            "minimum_known_pairs_per_state":8,"minimum_refit_gap_waves":2}
        registered=lifecycle.freeze_network_model_lifecycle_plan(plan,monitor,**settings)
        with self.assertRaisesRegex(ValueError,"explicit synthetic-live"):
            lifecycle.freeze_network_model_lifecycle_plan(plan,monitor,
                **(settings|{"authorization_ref":"production"}))
        forged=deepcopy(registered)
        forged["minimum_refit_gap_waves"]=1
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        path=Path(temp.name)/"lifecycle"
        address=Path(temp.name)/"lifecycle.sock"
        receipts.initialize_observation_store(path,frozen)
        child,call=self._serve(path,address)
        with self.assertRaisesRegex(ValueError,"explicit monitor"):
            network.NetworkForecastConsumer(path,address,plan,lifecycle_plan=registered)
        with self.assertRaisesRegex(ValueError,"does not replay exactly"):
            network.NetworkForecastConsumer(path,address,plan,monitor_plan=monitor,lifecycle_plan=forged)
        def consumer():
            return network.NetworkForecastConsumer(path,address,plan,monitor_plan=monitor,
                lifecycle_plan=registered)
        warm=consumer()
        skip=consumer()
        ordinary=network.NetworkForecastConsumer(path,address,plan,monitor_plan=monitor)
        pins=[]
        issued={}
        matured={}
        a={(0,1),(1,2),(2,3),(3,0)}
        b={(0,2),(1,3),(2,0),(3,1)}
        empty=warm.refresh(cursors=[])
        self.assertEqual(empty["lifecycle"]["status"],"PENDING_INITIALIZATION")
        for i in range(8):
            packets=[]
            for kind,values in (("relation",relation_rows(a if i<6 else b,
                    unknown=[(0,2)] if i==7 else [])),("behavior",[1,2,4,5])):
                packet=op.observation_packet_template(frozen,stream=kind,wave_id=f"w{i}")
                packet.update(source_revision=f"{kind}-{i}",actor_status=["PRESENT"]*4,
                    measurements=values)
                packets.append(packet)
            for q in (request(f"rel-{i}","submit",at(7*(i+1),.5),packets[0]),
                    request(f"beh-{i}","submit",at(7*(i+1),1),packets[1]),
                    request(f"close-{i}","advance",at(7*(i+1),2))):
                closed=call("submit",{"request":q})["receipt"]
            pins.append({"schema":CURSOR,**{k:closed[k] for k in
                ("protocol_hash","sequence","checkpoint_hash")}})
            live=warm.refresh(cursors=pins[:])
            normal=ordinary.refresh(cursors=pins[:])
            self.assertIsNone(normal["lifecycle"])
            self.assertEqual(live["folds"],normal["folds"])
            self.assertEqual(live["horizons"],normal["horizons"])
            self.assertEqual(live["monitoring"],normal["monitoring"])
            model=live["lifecycle"]
            self.assertEqual(model["lifecycle_plan_hash"],registered["plan_hash"])
            self.assertEqual(model["sampled_head"],pins[-1])
            self.assertEqual(model["result_hash"],_digest({k:v for k,v in model.items()
                if k!="result_hash"}))
            self.assertEqual(model["status"],"PENDING_INITIALIZATION" if i<2 else "ACTIVE")
            group=model["horizons"][0]
            self.assertEqual(group["scored_origin_count"],max(0,i-2))
            for fold in model["folds"]:
                origin=fold["origin_wave_id"]
                forecast=fold["forecast"]
                if forecast is not None:
                    if origin not in issued:
                        self.assertEqual(forecast["origin_wave_index"],i)
                        self.assertEqual(forecast["issuance_head"],pins[-1])
                        issued[origin]=deepcopy(forecast)
                    self.assertEqual(forecast,issued[origin])
                target=fold["targets"][0]
                if target["score"] is not None:
                    score=target["score"]
                    if origin not in matured:
                        self.assertEqual(score["target_cursor"],pins[-1])
                        self.assertEqual(score["forecast_hash"],issued[origin]["forecast_hash"])
                        matured[origin]=deepcopy(score)
                    self.assertEqual(score,matured[origin])
            if i==2:
                initial=group["active_epoch_hash"]
                self.assertEqual(len(group["retained_epochs"]),1)
                self.assertEqual(group["last_activation_origin_index"],2)
                self.assertEqual(issued["w2"]["horizons"][0]["recovery"]["decision"]["status"],
                    "INITIALIZE")
            if 2<i<6:
                self.assertEqual(group["active_epoch_hash"],initial)
            if i==6:
                decision=issued["w6"]["horizons"][0]["recovery"]["decision"]
                self.assertEqual(decision["status"],"REFIT")
                self.assertEqual(decision["previous_epoch_hash"],initial)
                self.assertEqual(decision["selected_epoch_hash"],group["active_epoch_hash"])
                self.assertNotEqual(group["active_epoch_hash"],initial)
                self.assertEqual(group["last_activation_origin_index"],6)
                self.assertEqual(len(group["retained_epochs"]),2)
                self.assertEqual(decision["comparison"]["origin_wave_indices"],[4,5])
                self.assertEqual(decision["comparison"]["evidence"][-1]["target_cursor"],pins[-1])
                self.assertAlmostEqual(decision["comparison"]["candidates"][initial]["brier_full_universe"],1/3)
                active=issued["w6"]["horizons"][0]["arms"]["recovery_aware"]
                self.assertEqual(active["probability_present"],{"absent":.25,"present":.5})
                self.assertEqual(active["training_cursors"],pins[4:7])
            if i==3:
                cold=consumer()
            if i>=3:
                missed=cold.refresh(cursors=pins[:])
                self.assertEqual(missed["lifecycle"]["status"],"MISSED_INITIALIZATION")
                self.assertTrue(all(f["forecast"] is None for f in missed["lifecycle"]["folds"]))
                self.assertTrue(all(g["active_epoch_hash"] is None for g in missed["lifecycle"]["horizons"]))
            if i!=4:
                skipped=skip.refresh(cursors=pins[:])
                if i>=5:
                    self.assertEqual(skipped["lifecycle"]["status"],"ACTIVE")
                    self.assertEqual(skipped["lifecycle"]["folds"][2]["origin_wave_id"],"w4")
                    self.assertEqual(skipped["lifecycle"]["folds"][2]["status"],"MISSED_ISSUANCE")
                    self.assertIsNone(skipped["lifecycle"]["horizons"][0]["matured_summary"])
                if i==6:
                    decision=skipped["lifecycle"]["folds"][-1]["forecast"]["horizons"][0]["recovery"]["decision"]
                    self.assertEqual(decision["status"],"KEEP_UNAVAILABLE_SENTINEL")
                    self.assertEqual(len(skipped["lifecycle"]["horizons"][0]["retained_epochs"]),1)
            with (patch.object(adaptation,"_epoch",side_effect=AssertionError("duplicate fit")),
                    patch.object(recovery._RecoveryState,"score",side_effect=AssertionError("duplicate shadow score")),
                    patch.object(recovery._RecoveryState,"issue",side_effect=AssertionError("duplicate activation"))):
                self.assertEqual(warm.refresh(cursors=pins[:]),live)
        self.assertEqual(len(issued),5)
        self.assertEqual(len(matured),5)
        self.assertEqual(matured["w6"]["shadow_evaluation"]["candidates"][
            group["active_epoch_hash"]]["n_scored"],11)
        self.assertIsNone(matured["w6"]["shadow_evaluation"]["candidates"][
            group["active_epoch_hash"]]["brier_full_universe"])
        self.assertIsNone(group["complete_schedule_summary"]["models"]["recovery_aware"]["brier_full_universe"])
        snapshot=deepcopy(model)
        model["horizons"][0]["retained_epochs"].clear()
        self.assertEqual(warm.refresh(cursors=pins[:])["lifecycle"],snapshot)
        revised={**packets[0],"source_revision":"relation-7-late","measurements":relation_rows(b)}
        predecessor=next(slot["active_packet_hash"] for slot in closed["slots"]
            if slot["wave_id"]=="w7" and slot["stream"]=="relation")
        call("submit",{"request":request("late","revise",at(65),revised,
            predecessor=predecessor,review="synthetic-review:late-control")})
        with (patch.object(adaptation,"_epoch",side_effect=AssertionError("late refit")),
                patch.object(recovery._RecoveryState,"score",side_effect=AssertionError("late shadow rescore"))):
            corrected=warm.refresh(cursors=pins[:])["lifecycle"]
        self.assertNotEqual(corrected["sampled_head"],snapshot["sampled_head"])
        self.assertEqual(corrected["folds"],snapshot["folds"])
        self.assertEqual(corrected["horizons"],snapshot["horizons"])
        withdrawn={**packets[1],"source_revision":"behavior-7-withdrawn",
            "actor_status":["WITHDRAWN","PRESENT","PRESENT","PRESENT"],"measurements":[None,2,4,5]}
        predecessor=next(slot["active_packet_hash"] for slot in closed["slots"]
            if slot["wave_id"]=="w7" and slot["stream"]=="behavior")
        call("submit",{"request":request("withdraw","revise",at(66),withdrawn,
            predecessor=predecessor,review="synthetic-review:withdrawal")})
        for reader in (warm,skip,cold):
            with self.assertRaisesRegex(ValueError,"withdrawal requires governance review"):
                reader.refresh(cursors=pins[:])
            tracker=reader._lifecycle.tracker
            self.assertFalse(any((tracker.issued,tracker.scores,tracker.fixed,tracker.active,tracker.refits)))
            archive=tracker.recovery
            self.assertFalse(any((archive.archives,archive.initial,archive.active,
                archive.last_switch,archive.shadows)))
        self.assertEqual(snapshot["folds"][0]["forecast"],issued["w2"])
        print("NETWORK_LIVE_LIFECYCLE_JSON="+json.dumps({
            "plan_hash":registered["plan_hash"],"report_hash":snapshot["result_hash"],
            "initial_epoch_hash":initial,"active_epoch_hash":group["active_epoch_hash"],
            "issued_count":len(issued),"scored_count":len(matured),
            "refit_origin_index":6,"late_revision_immutable":True,
            "cold_start_blocked":True,"withdrawal_cleared":True},sort_keys=True),flush=True)
        call("shutdown",{})
        out,err=child.communicate(timeout=20)
        self.assertEqual(child.returncode,0,(out,err))

    def test_live_long_schedule_restores_retained_epochs_across_owner_and_consumer_restart(self):
        evidence_path=Path(__file__).resolve().parents[1]/(
            "docs/experiments/2026-11-28-llm/native-run-65-network-recovery-calibration.json")
        evidence=json.loads(evidence_path.read_text(encoding="utf-8"))
        self.assertEqual(evidence["status"],"HELDOUT_GATES_MET")
        self.assertEqual(evidence["selected_recovery_policy"]["candidate_id"],"compact")
        spec=protocol()
        spec["retention_until"]=at(160)
        def waves(n):
            return [{"wave_id":f"w{i}","time_index":i,"observed_at":at(7*(i+1)),
                "receipt_deadline":at(7*(i+1),2)} for i in range(n)]
        spec["waves"]=waves(16)
        frozen=op.freeze_observation_protocol(spec)
        self.assertEqual(bridge.MAX_WAVES,tracking.MAX_REGISTERED_VIEWS)
        self.assertEqual(bridge.MAX_WAVES,16)
        too_long=deepcopy(spec)
        too_long["waves"]=waves(17)
        op.freeze_observation_protocol(too_long)
        with self.assertRaisesRegex(ValueError,"at most .*16 waves"):
            bridge._limits(too_long)
        plan=network.freeze_network_forecast_plan(frozen,initial_history_waves=3,horizons=[1])
        monitor=network.freeze_network_monitor_plan(plan,reference_origins=2,rolling_origins=2,
            **evidence["selected_monitor_policy"]["thresholds"])
        registered=lifecycle.freeze_network_model_lifecycle_plan(plan,monitor,
            monitor_policy=evidence["selected_monitor_policy"],recovery_policy=evidence["selected_recovery_policy"],
            authorization_ref="synthetic-live-native-6b",rolling_history_waves=3,
            minimum_known_pairs_per_state=8,minimum_refit_gap_waves=2)
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        path=Path(temp.name)/"long-lifecycle"
        address=Path(temp.name)/"long-lifecycle.sock"
        receipts.initialize_observation_store(path,frozen)
        child,call=self._serve(path,address)
        root=Path(temp.name)/"consumer"
        failed_root=Path(temp.name)/"failed-consumer"
        key=Path(temp.name)/"lifecycle.key"
        key.write_bytes(os.urandom(32))
        key.chmod(0o600)
        wrong_key=Path(temp.name)/"wrong.key"
        wrong_key.write_bytes(bytes(b^0xff for b in key.read_bytes()))
        wrong_key.chmod(0o600)
        arguments={"path":str(path),"address":str(address),"plan":plan,"monitor_plan":monitor,
            "lifecycle_plan":registered,"checkpoint_directory":str(root),"key_path":str(key)}
        failed_arguments=arguments|{"checkpoint_directory":str(failed_root)}
        session=ExitStack()
        self.addCleanup(session.close)
        warm=session.enter_context(persistent.open_persistent_network_forecast_consumer(
            **arguments,mode="initialize"))
        with self.assertRaisesRegex(ValueError,"already in use"):
            with persistent.open_persistent_network_forecast_consumer(**arguments,mode="resume"):
                self.fail("second consumer acquired persistent ownership")
        pins=[]
        # A distinct Python process restores a durable checkpoint, optionally
        # verifies zero duplicate computation, and exits without running
        # the context manager cleanup (the OS releases its writer lock).
        child_script="""
import json,os,sys
from contextlib import ExitStack
from unittest.mock import patch
from sociolab import network_horizon_forecast as nf
from sociolab import network_adaptation_study as ad
from sociolab import network_recovery_study as rec
from sociolab import network_lifecycle_checkpoint as cp
config=json.load(sys.stdin)
with cp.open_persistent_network_forecast_consumer(**config["arguments"],mode="resume") as consumer:
    with ExitStack() as stack:
        if config["no_work"]:
            for module,name in ((nf,"_artifact"),(nf,"_score_horizon"),(nf,"_monitor_window"),
                    (ad,"_epoch"),(rec._RecoveryState,"score"),(rec._RecoveryState,"issue")):
                stack.enter_context(patch.object(module,name,side_effect=AssertionError("duplicate "+name)))
        report=consumer.refresh(cursors=config["pins"])
    print(json.dumps(report,sort_keys=True),flush=True)
    os._exit(0)
"""
        def run_child(no_work):
            process=subprocess.run([sys.executable,"-c",child_script],
                input=json.dumps({"arguments":arguments,"pins":pins,"no_work":no_work}),
                text=True,capture_output=True,timeout=90)
            self.assertEqual(process.returncode,0,process.stderr)
            return json.loads(process.stdout)
        def restored(expected):
            nonlocal warm
            warm=session.enter_context(persistent.open_persistent_network_forecast_consumer(
                **arguments,mode="resume"))
            with (patch.object(network,"_artifact",side_effect=AssertionError("duplicate canonical fit")),
                    patch.object(network,"_score_horizon",side_effect=AssertionError("duplicate canonical score")),
                    patch.object(network,"_monitor_window",side_effect=AssertionError("duplicate monitor window")),
                    patch.object(adaptation,"_epoch",side_effect=AssertionError("duplicate epoch fit")),
                    patch.object(recovery._RecoveryState,"score",side_effect=AssertionError("duplicate shadow score")),
                    patch.object(recovery._RecoveryState,"issue",side_effect=AssertionError("duplicate activation"))):
                self.assertEqual(warm.refresh(cursors=pins[:]),expected)
        filename=root/persistent.FILENAME
        issued={}
        scored={}
        a={(0,1),(1,2),(2,3),(3,0)}
        b={(0,2),(1,3),(2,0),(3,1)}
        # Exact endpoint controls: stable A, three alternating transitions,
        # stable B, two alternating transitions, stable B, then a lost dyad.
        # No latent phase labels are passed to the live consumer.
        states=[a]*6+[b,a,b,b,b,a,b,b,b,b]
        expected_actions={2:"INITIALIZE",6:"REFIT",8:"REFIT",10:"REUSE_ARCHIVED_EPOCH",
            12:"REUSE_ARCHIVED_EPOCH",14:"REUSE_ARCHIVED_EPOCH"}
        actions={}
        epochs={}
        for i,edges in enumerate(states):
            for kind,values in (("relation",relation_rows(edges,
                    unknown=[(0,2)] if i==15 else [])),("behavior",[1,2,4,5])):
                packet=op.observation_packet_template(frozen,stream=kind,wave_id=f"w{i}")
                packet.update(source_revision=f"{kind}-{i}",actor_status=["PRESENT"]*4,measurements=values)
                instant=at(7*(i+1),.5 if kind=="relation" else 1)
                call("submit",{"request":request(f"{kind}-{i}","submit",instant,packet)})
            closed=call("submit",{"request":request(f"close-{i}","advance",at(7*(i+1),2))})
            self.assertEqual(len(closed["bridge_checkpoint"]["waves"]),16)
            receipt=closed["receipt"]
            self.assertEqual(receipt["sequence"],3*(i+1))
            pins.append({"schema":CURSOR,**{k:receipt[k] for k in
                ("protocol_hash","sequence","checkpoint_hash")}})
            if i==10:
                session.close()
                # New actual issuance and archive reuse in a separate
                # process, followed by abrupt process exit.
                live=run_child(no_work=False)
                restored(live)
            else:
                live=warm.refresh(cursors=pins[:])
            durable=json.loads(filename.read_text(encoding="utf-8"))["payload"]
            self.assertEqual(durable["anchor"],pins[-1])
            self.assertEqual(durable["cursors"],pins)
            self.assertEqual(persistent._expand_report(durable["report"],durable["epochs"]),live)
            if i in (2,3):
                mode="initialize" if i==2 else "resume"
                with persistent.open_persistent_network_forecast_consumer(
                        **failed_arguments,mode=mode) as alternate:
                    self.assertEqual(alternate.refresh(cursors=pins[:]),live)
            if i==4:
                failed_file=failed_root/persistent.FILENAME
                previous_bytes=failed_file.read_bytes()
                with persistent.open_persistent_network_forecast_consumer(
                        **failed_arguments,mode="resume") as alternate:
                    with (patch.object(persistent,"_write_checkpoint",side_effect=OSError("injected publish failure")),
                            self.assertRaisesRegex(OSError,"injected publish failure")):
                        alternate.refresh(cursors=pins[:])
                    self.assertEqual(failed_file.read_bytes(),previous_bytes)
                    with self.assertRaisesRegex(ValueError,"closed or failed"):
                        alternate.refresh(cursors=pins[:])
            if i==5:
                with persistent.open_persistent_network_forecast_consumer(
                        **failed_arguments,mode="resume") as alternate:
                    caught=alternate.refresh(cursors=pins[:])
                    self.assertEqual(caught["lifecycle"]["folds"][2]["origin_wave_id"],"w4")
                    self.assertEqual(caught["lifecycle"]["folds"][2]["status"],"MISSED_ISSUANCE")
                    self.assertIsNone(caught["lifecycle"]["folds"][2]["forecast"])
                    self.assertIsNone(caught["lifecycle"]["horizons"][0]["matured_summary"])
                    self.assertEqual(caught["lifecycle"]["folds"][3]["forecast"]["issuance_head"],pins[-1])
            model=live["lifecycle"]
            group=model["horizons"][0]
            self.assertEqual(model["sampled_head"],pins[-1])
            self.assertEqual(model["result_hash"],_digest({k:v for k,v in model.items()
                if k!="result_hash"}))
            for fold in model["folds"]:
                origin=fold["origin_wave_id"]
                forecast=fold["forecast"]
                if forecast is not None:
                    if origin not in issued:
                        self.assertEqual(forecast["origin_wave_index"],i)
                        self.assertEqual(forecast["issuance_head"],pins[-1])
                        estimate=forecast["horizons"][0]
                        saved=estimate["recovery"]
                        decision=saved["decision"]
                        epoch=estimate["arms"]["recovery_aware"]
                        status=decision["status"]
                        if status in ("INITIALIZE","REFIT","REUSE_ARCHIVED_EPOCH"):
                            self.assertEqual(status,expected_actions[i])
                            actions[i]=status
                            epochs[i]=epoch
                        elif i in expected_actions:
                            self.fail(f"missing registered control action at {i}: {status}")
                        if status=="REUSE_ARCHIVED_EPOCH":
                            self.assertEqual(decision["comparison"]["origin_wave_indices"],[i-2,i-1])
                            self.assertEqual(decision["comparison"]["evidence"][-1]["target_cursor"],pins[-1])
                            self.assertEqual(epoch,epochs[2] if i in (10,14) else epochs[8])
                            previous=decision["previous_epoch_hash"]
                            candidates=decision["comparison"]["candidates"]
                            self.assertGreaterEqual(candidates[previous]["brier_full_universe"]-
                                candidates[epoch["epoch_hash"]]["brier_full_universe"],.01)
                            self.assertIsNone(decision["evicted_epoch_hash"])
                        if i==8:
                            self.assertEqual(decision["evicted_epoch_hash"],epochs[6]["epoch_hash"])
                            self.assertEqual({e["epoch_hash"] for e in group["retained_epochs"]},
                                {epochs[2]["epoch_hash"],epochs[8]["epoch_hash"]})
                        issued[origin]=deepcopy(forecast)
                    self.assertEqual(forecast,issued[origin])
                    self.assertEqual(forecast["forecast_hash"],_digest({k:v for k,v in forecast.items()
                        if k!="forecast_hash"}))
                score=fold["targets"][0]["score"]
                if score is not None:
                    if origin not in scored:
                        self.assertEqual(score["target_cursor"],pins[-1])
                        self.assertEqual(score["forecast_hash"],issued[origin]["forecast_hash"])
                        scored[origin]=deepcopy(score)
                    self.assertEqual(score,scored[origin])
                    self.assertEqual(score["score_hash"],_digest({k:v for k,v in score.items() if k!="score_hash"}))
            if i==8:
                # Restart only the observation-service owner, retaining the
                # existing consumer. Replayed service receipt identity must
                # not change the already-issued model or activate it again.
                before=deepcopy(live)
                call("shutdown",{})
                out,err=child.communicate(timeout=20)
                self.assertEqual(child.returncode,0,(out,err))
                child,call=self._serve(path,address)
                with (patch.object(adaptation,"_epoch",side_effect=AssertionError("owner restart refit")),
                        patch.object(recovery._RecoveryState,"score",side_effect=AssertionError("owner restart rescore")),
                        patch.object(recovery._RecoveryState,"issue",side_effect=AssertionError("owner restart activation"))):
                    self.assertEqual(warm.refresh(cursors=pins[:]),before)
                session.close()
                with self.assertRaisesRegex(ValueError,"closed or failed"):
                    warm.refresh(cursors=pins[:])
                authentic=filename.read_bytes()
                tampered=json.loads(authentic)
                tampered["payload"]["report"]["lifecycle"]["status"]="PENDING_INITIALIZATION"
                filename.write_text(json.dumps(tampered),encoding="utf-8")
                with self.assertRaisesRegex(ValueError,"MAC mismatch"):
                    with persistent.open_persistent_network_forecast_consumer(**arguments,mode="resume"):
                        self.fail("tampered checkpoint admitted")
                filename.write_bytes(authentic)
                with self.assertRaisesRegex(ValueError,"MAC mismatch"):
                    with persistent.open_persistent_network_forecast_consumer(
                            **(arguments|{"key_path":str(wrong_key)}),mode="resume"):
                        self.fail("wrong key admitted")
                self.assertEqual(run_child(no_work=True),before)
                restored(before)
            self.assertLessEqual(len(group["retained_epochs"]),2)
        self.assertEqual(actions,expected_actions)
        self.assertEqual(len(issued),13)
        self.assertEqual(len(scored),13)
        self.assertEqual(epochs[6]["probability_present"],{"absent":.25,"present":.5})
        self.assertEqual(epochs[8]["probability_present"],{"absent":.5,"present":0.0})
        self.assertEqual(epochs[10],epochs[2])
        self.assertEqual(epochs[12],epochs[8])
        self.assertEqual(epochs[14],epochs[2])
        self.assertEqual(group["active_epoch_hash"],epochs[2]["epoch_hash"])
        self.assertEqual(group["last_activation_origin_index"],14)
        self.assertEqual(group["scored_origin_count"],13)
        self.assertIsNone(group["complete_schedule_summary"]["models"]["recovery_aware"]["brier_full_universe"])
        self.assertEqual(scored["w14"]["shadow_evaluation"]["candidates"][epochs[2]["epoch_hash"]]["n_scored"],11)
        self.assertIsNone(scored["w14"]["shadow_evaluation"]["candidates"][epochs[2]["epoch_hash"]]["brier_full_universe"])
        # The old checkpoint and derived-record limits are unchanged; a
        # withdrawal still clears every model, including evicted-era scores.
        self.assertEqual(bridge.MAX_CHECKPOINTS,65)
        self.assertEqual(bridge.MAX_DERIVED_RECORDS,12000)
        prior=next(slot["active_packet_hash"] for slot in receipt["slots"]
            if slot["wave_id"]=="w15" and slot["stream"]=="behavior")
        withdrawn={**packet,"source_revision":"behavior-15-withdrawn",
            "actor_status":["WITHDRAWN","PRESENT","PRESENT","PRESENT"],"measurements":[None,2,4,5]}
        session.close()
        call("submit",{"request":request("withdraw","revise",at(114),withdrawn,
            predecessor=prior,review="synthetic-review:withdrawal")})
        for config in (arguments,failed_arguments):
            with persistent.open_persistent_network_forecast_consumer(**config,mode="resume") as withdrawn_reader:
                with (patch.object(persistent,"_restore_report",side_effect=AssertionError("withdrawn restoration")),
                        self.assertRaisesRegex(ValueError,"withdrawal requires governance review")):
                    withdrawn_reader.refresh(cursors=pins[:])
                tracker=withdrawn_reader._lifecycle.tracker
                self.assertFalse(any((tracker.issued,tracker.scores,tracker.fixed,tracker.active,tracker.refits)))
                self.assertFalse(any((tracker.recovery.archives,tracker.recovery.initial,tracker.recovery.active,
                    tracker.recovery.last_switch,tracker.recovery.shadows)))
            tombstone=Path(config["checkpoint_directory"])/persistent.FILENAME
            payload=json.loads(tombstone.read_text(encoding="utf-8"))["payload"]
            self.assertTrue(payload["withdrawn"])
            self.assertIsNone(payload["report"])
            self.assertEqual(payload["epochs"],{})
            self.assertEqual(payload["cursors"],[])
            self.assertEqual(payload["anchor"]["sequence"],49)
            with self.assertRaisesRegex(ValueError,"withdrawal requires governance review"):
                with persistent.open_persistent_network_forecast_consumer(**config,mode="resume"):
                    self.fail("withdrawn checkpoint resumed")
        print("NETWORK_PERSISTENT_LIFECYCLE_JSON="+json.dumps({
            "plan_hash":registered["plan_hash"],"report_hash":model["result_hash"],
            "forecast_count":len(issued),"scored_count":len(scored),"checkpoint_sequence":receipt["sequence"],
            "actions":actions,"initial_epoch_hash":epochs[2]["epoch_hash"],
            "evicted_epoch_hash":epochs[6]["epoch_hash"],"reused_shock_epoch_hash":epochs[8]["epoch_hash"],
            "owner_restart_preserved":True,"consumer_process_restart_preserved":True,
            "child_process_reuse_committed":True,"failed_publication_not_backfilled":True,
            "wrong_key_and_tamper_rejected":True,"withdrawal_tombstones":2},sort_keys=True),flush=True)
        call("shutdown",{})
        out,err=child.communicate(timeout=20)
        self.assertEqual(child.returncode,0,(out,err))

    def test_compact_persistent_multihorizon_catchup_source_anchor_and_retention(self):
        evidence=json.loads((Path(__file__).resolve().parents[1]/
            "docs/experiments/2026-11-28-llm/native-run-65-network-recovery-calibration.json").read_text(encoding="utf-8"))
        spec=protocol()
        spec["retention_until"]=at(120)
        spec["waves"]=[{"wave_id":f"w{i}","time_index":i,"observed_at":at(7*(i+1)),
            "receipt_deadline":at(7*(i+1),2)} for i in range(16)]
        frozen=op.freeze_observation_protocol(spec)
        plan=network.freeze_network_forecast_plan(frozen,initial_history_waves=4,horizons=[1,2,3])
        monitor=network.freeze_network_monitor_plan(plan,reference_origins=2,rolling_origins=2,
            **evidence["selected_monitor_policy"]["thresholds"])
        registered=lifecycle.freeze_network_model_lifecycle_plan(plan,monitor,
            monitor_policy=evidence["selected_monitor_policy"],recovery_policy=evidence["selected_recovery_policy"],
            authorization_ref="synthetic-live-native-6d",rolling_history_waves=4,
            minimum_known_pairs_per_state=8,minimum_refit_gap_waves=2)
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root=Path(temp.name)
        path=root/"observations"
        address=root/"multi.sock"
        key=root/"lifecycle.key"
        key.write_bytes(os.urandom(32))
        key.chmod(0o600)
        private=root/"lifecycle"
        receipts.initialize_observation_store(path,frozen)
        child,call=self._serve(path,address)
        settings={"monitor_plan":monitor,"lifecycle_plan":registered}
        arguments={"path":path,"address":address,"plan":plan,**settings,
            "checkpoint_directory":private,"key_path":key}
        session=ExitStack()
        self.addCleanup(session.close)
        consumer=session.enter_context(persistent.open_persistent_network_forecast_consumer(
            **arguments,mode="initialize"))
        control=network.NetworkForecastConsumer(path,address,plan,**settings)
        filename=private/persistent.FILENAME
        pins=[]
        a={(0,1),(1,2),(2,3),(3,0)}
        b={(0,2),(1,3),(2,0),(3,1)}
        states=[a]*6+[b,a,b,b,b,a,b,b,b,b]
        # Both readers miss exactly w7 and w8. Later targets of genuinely
        # issued w4,w5,w6 forecasts mature in one catch-up refresh.
        old_forecasts={}
        old_scores={}
        peak_bytes=0
        last=None
        for i,edges in enumerate(states):
            for kind,values in (("relation",relation_rows(edges,
                    unknown=[(0,2)] if i==15 else [])),("behavior",[1,2,4,5])):
                packet=op.observation_packet_template(frozen,stream=kind,wave_id=f"w{i}")
                packet.update(source_revision=f"{kind}-{i}",actor_status=["PRESENT"]*4,measurements=values)
                instant=at(7*(i+1),.5 if kind=="relation" else 1)
                call("submit",{"request":request(f"{kind}-{i}","submit",instant,packet)})
            closed=call("submit",{"request":request(f"close-{i}","advance",at(7*(i+1),2))})["receipt"]
            pins.append({"schema":CURSOR,**{k:closed[k] for k in
                ("protocol_hash","sequence","checkpoint_hash")}})
            if i in (7,8):
                self.assertEqual(filename.read_bytes(),last_bytes)
                continue
            if i==9:
                consumer=session.enter_context(persistent.open_persistent_network_forecast_consumer(
                    **arguments,mode="resume"))
                with (patch.object(network,"_artifact",wraps=network._artifact) as fits,
                        patch.object(network,"_score_horizon",wraps=network._score_horizon) as scoring,
                        patch.object(recovery._RecoveryState,"score",autospec=True,
                            side_effect=recovery._RecoveryState.score) as shadows):
                    live=consumer.refresh(cursors=pins[:])
                # The new origin is w9; no retrospective fit at w7 or w8.
                # w4+h3, w5+h2/h3 and w6+h1/h2/h3 are six new scores.
                self.assertEqual(fits.call_count,1)
                self.assertEqual(scoring.call_count,6)
                self.assertEqual(shadows.call_count,6)
            else:
                live=consumer.refresh(cursors=pins[:])
            self.assertEqual(live,control.refresh(cursors=pins[:]))
            envelope=json.loads(filename.read_text(encoding="utf-8"))
            self.assertEqual(envelope["schema"],persistent.SCHEMA)
            payload=envelope["payload"]
            self.assertEqual(payload["anchor"],pins[-1])
            self.assertEqual(payload["cursors"],pins)
            self.assertEqual(persistent._expand_report(payload["report"],payload["epochs"]),live)
            expected_epochs={}
            references=[]
            for fold in live["lifecycle"]["folds"]:
                forecast=fold["forecast"]
                if forecast is None:
                    continue
                origin=fold["origin_wave_id"]
                if origin in old_forecasts:
                    self.assertEqual(forecast,old_forecasts[origin])
                old_forecasts[origin]=deepcopy(forecast)
                for estimate in forecast["horizons"]:
                    refs=list(estimate["arms"].values())+[estimate["recovery"]["active_epoch"]]+estimate["recovery"]["shadow_epochs"]
                    for epoch in refs:
                        expected_epochs[epoch["epoch_hash"]]=epoch
                        references.append(epoch["epoch_hash"])
                for target in fold["targets"]:
                    if target["score"] is not None:
                        item=target["score"]
                        k=(origin,target["horizon"])
                        if k in old_scores:
                            self.assertEqual(item,old_scores[k])
                        old_scores[k]=deepcopy(item)
                        self.assertEqual(item["target_cursor"],pins[forecast["origin_wave_index"]+target["horizon"]])
            for horizon in live["lifecycle"]["horizons"]:
                for epoch in horizon["retained_epochs"]:
                    expected_epochs[epoch["epoch_hash"]]=epoch
                    references.append(epoch["epoch_hash"])
            self.assertEqual(payload["epochs"],expected_epochs)
            peak_bytes=max(peak_bytes,filename.stat().st_size)
            if expected_epochs:
                self.assertGreater(len(references),len(expected_epochs))
            if i==6:
                # A genuine partial-maturity snapshot spans all three
                # horizons. Abruptly stop the consumer before later origins.
                self.assertEqual([h["scored_origin_count"] for h in live["lifecycle"]["horizons"]],[3,2,1])
                self.assertEqual([t["status"] for t in live["lifecycle"]["folds"][2]["targets"]],
                    ["SCORED","PENDING_TARGET","PENDING_TARGET"])
                last_bytes=filename.read_bytes()
                session.close()
            last=live
        self.assertEqual(len(old_forecasts),8)
        self.assertEqual(len(old_scores),24)
        self.assertEqual([h["scored_origin_count"] for h in last["lifecycle"]["horizons"]],[8,8,8])
        self.assertEqual([h["matured_origin_count"] for h in last["lifecycle"]["horizons"]],[10,10,10])
        for origin in ("w7","w8"):
            fold=next(f for f in last["lifecycle"]["folds"] if f["origin_wave_id"]==origin)
            self.assertEqual(fold["status"],"MISSED_ISSUANCE")
            self.assertIsNone(fold["forecast"])
            self.assertTrue(all(t["score"] is None for t in fold["targets"]))
        for horizon in last["lifecycle"]["horizons"]:
            self.assertIsNone(horizon["complete_schedule_summary"])
        # Measure actual canonical checkpoint bytes against the former
        # expanded-report representation at identical report content.
        raw=filename.read_bytes()
        envelope=json.loads(raw)
        payload=envelope["payload"]
        expanded={k:v for k,v in payload.items() if k!="epochs"}
        expanded["report"]=last
        expanded_bytes=len(persistent._canonical({**envelope,"payload":expanded}))+1
        compact_bytes=len(raw)
        self.assertLess(compact_bytes,expanded_bytes)
        self.assertEqual(last["sampled_head"]["sequence"],48)
        with (patch.object(persistent,"_pack_report",side_effect=AssertionError("unchanged report packed")),
                patch.object(persistent,"_write_checkpoint",side_effect=AssertionError("unchanged report written"))):
            self.assertEqual(consumer.refresh(cursors=pins[:]),last)
        # Source retention is a source-time boundary, not wall-clock
        # deletion. Reject a new operation exactly at its deadline.
        before=call("head",{})["receipt"]
        with self.assertRaisesRegex(ValueError,"outside declared retention window"):
            call("submit",{"request":request("expired","advance",spec["retention_until"])})
        self.assertEqual(call("head",{})["receipt"],before)
        self.assertEqual(consumer.refresh(cursors=pins[:]),last)
        # Anchor an actual later source commit without adding another pin.
        anchor=call("submit",{"request":request("tail-original","advance",at(114))})["receipt"]
        self.assertEqual(anchor["sequence"],49)
        anchored=consumer.refresh(cursors=pins[:])
        self.assertEqual(anchored["sampled_head"]["checkpoint_hash"],anchor["checkpoint_hash"])
        durable=filename.read_bytes()
        session.close()
        call("shutdown",{})
        out,err=child.communicate(timeout=20)
        self.assertEqual(child.returncode,0,(out,err))
        # Private synthetic fixture only: fork the last *un-pinned* receipt,
        # retaining the directory identity, protocol and all deadline pins.
        # A genuine alternate owner commits a different tail at sequence 49.
        tail=path/"00000049.json"
        original=root/"original-tail.json"
        tail.rename(original)
        child,call=self._serve(path,address)
        fork=call("submit",{"request":request("tail-alternate","advance",at(114))})["receipt"]
        self.assertEqual(fork["sequence"],49)
        self.assertNotEqual(fork["checkpoint_hash"],anchor["checkpoint_hash"])
        with persistent.open_persistent_network_forecast_consumer(**arguments,mode="resume") as rejected:
            with (patch.object(persistent,"_expand_report",side_effect=AssertionError("forked restore")),
                    self.assertRaisesRegex(ValueError,"anchor differs")):
                rejected.refresh(cursors=pins[:])
            self.assertFalse(rejected._forecasts)
        self.assertEqual(filename.read_bytes(),durable)
        call("shutdown",{})
        out,err=child.communicate(timeout=20)
        self.assertEqual(child.returncode,0,(out,err))
        tail.unlink()
        original.rename(tail)
        child,call=self._serve(path,address)
        with persistent.open_persistent_network_forecast_consumer(**arguments,mode="resume") as restored:
            with (patch.object(network,"_artifact",side_effect=AssertionError("restored fit")),
                    patch.object(network,"_score_horizon",side_effect=AssertionError("restored score")),
                    patch.object(network,"_monitor_window",side_effect=AssertionError("restored window")),
                    patch.object(persistent,"_pack_report",side_effect=AssertionError("restored repack")),
                    patch.object(persistent,"_write_checkpoint",side_effect=AssertionError("restored rewrite"))):
                self.assertEqual(restored.refresh(cursors=pins[:]),anchored)
        self.assertEqual(filename.read_bytes(),durable)
        # Real withdrawal on the original authenticated branch.
        prior=next(slot["active_packet_hash"] for slot in anchor["slots"]
            if slot["wave_id"]=="w15" and slot["stream"]=="behavior")
        withdrawn={**packet,"source_revision":"behavior-15-withdrawn",
            "actor_status":["WITHDRAWN","PRESENT","PRESENT","PRESENT"],"measurements":[None,2,4,5]}
        call("submit",{"request":request("withdraw","revise",at(115),withdrawn,
            predecessor=prior,review="synthetic-review:withdrawal")})
        with persistent.open_persistent_network_forecast_consumer(**arguments,mode="resume") as revoked:
            with (patch.object(persistent,"_expand_report",side_effect=AssertionError("withdrawn expansion")),
                    self.assertRaisesRegex(ValueError,"withdrawal requires governance review")):
                revoked.refresh(cursors=pins[:])
        tombstone=json.loads(filename.read_text(encoding="utf-8"))["payload"]
        self.assertTrue(tombstone["withdrawn"])
        self.assertEqual(tombstone["epochs"],{})
        self.assertIsNone(tombstone["report"])
        self.assertEqual(tombstone["anchor"]["sequence"],50)
        print("NETWORK_COMPACT_LIFECYCLE_JSON="+json.dumps({
            "plan_hash":registered["plan_hash"],"report_hash":last["result_hash"],
            "forecast_count":len(old_forecasts),"score_count":len(old_scores),
            "missed_origins":["w7","w8"],"catchup_new_scores":6,"horizons":[1,2,3],
            "unique_epochs":len(expected_epochs),"epoch_references":len(references),
            "compact_checkpoint_bytes":compact_bytes,"expanded_checkpoint_bytes":expanded_bytes,
            "peak_checkpoint_bytes":peak_bytes,"source_fork_rejected":True,
            "retention_boundary_rejected":True,"withdrawal_epoch_table_cleared":True},sort_keys=True),flush=True)
        call("shutdown",{})
        out,err=child.communicate(timeout=20)
        self.assertEqual(child.returncode,0,(out,err))

    def test_registered_window_rollover_drains_original_issuances_and_withdraws_both(self):
        evidence=json.loads((Path(__file__).resolve().parents[1]/
            "docs/experiments/2026-11-28-llm/native-run-65-network-recovery-calibration.json").read_text(encoding="utf-8"))
        spec=protocol()
        spec["retention_until"]=at(120)
        spec["waves"]=[{"wave_id":f"w{i}","time_index":i,"observed_at":at(7*(i+1)),
            "receipt_deadline":at(7*(i+1),2)} for i in range(16)]
        frozen=op.freeze_observation_protocol(spec)
        options={"initial_history_waves":4,"horizons":[1,2,3]}
        complete=network.freeze_network_forecast_plan(frozen,**options)
        plans=network.freeze_network_forecast_windows(frozen,**options,origin_counts=[5,5])
        self.assertEqual([f for plan in plans for f in plan["folds"]],complete["folds"])
        self.assertNotEqual(plans[0]["plan_hash"],plans[1]["plan_hash"])
        with self.assertRaisesRegex(ValueError,"partition"):
            network.freeze_network_forecast_windows(frozen,**options,origin_counts=[5,4])
        with self.assertRaisesRegex(ValueError,"issuance window"):
            network.freeze_network_forecast_plan(frozen,**options,origin_count=11)
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root=Path(temp.name)
        path=root/"observations"
        address=root/"rollover.sock"
        key=root/"lifecycle.key"
        key.write_bytes(os.urandom(32))
        key.chmod(0o600)
        receipts.initialize_observation_store(path,frozen)
        child,call=self._serve(path,address)
        arguments=[]
        for index,plan in enumerate(plans):
            monitor=network.freeze_network_monitor_plan(plan,reference_origins=2,rolling_origins=2,
                **evidence["selected_monitor_policy"]["thresholds"])
            registered=lifecycle.freeze_network_model_lifecycle_plan(plan,monitor,
                monitor_policy=evidence["selected_monitor_policy"],recovery_policy=evidence["selected_recovery_policy"],
                authorization_ref=f"synthetic-live-rollover-{index}",rolling_history_waves=4,
                minimum_known_pairs_per_state=8,minimum_refit_gap_waves=2)
            arguments.append({"path":path,"address":address,"plan":plan,"monitor_plan":monitor,
                "lifecycle_plan":registered,"checkpoint_directory":root/f"window-{index}","key_path":key})
        supervised={"path":path,"address":address,"window_plans":plans,
            "monitor_plans":[a["monitor_plan"] for a in arguments],
            "lifecycle_plans":[a["lifecycle_plan"] for a in arguments],
            "checkpoint_directory":root/"supervised","key_path":key,
            "checkpoint_budget_bytes":8*1024*1024}
        coordinated=ExitStack()
        self.addCleanup(coordinated.close)
        coordinator=coordinated.enter_context(windows.open_network_window_supervisor(
            **supervised,mode="initialize"))
        first=ExitStack()
        second=ExitStack()
        self.addCleanup(first.close)
        self.addCleanup(second.close)
        old=first.enter_context(persistent.open_persistent_network_forecast_consumer(
            **arguments[0],mode="initialize"))
        self.assertEqual(old.window_phase,"WARMUP")
        pins=[]
        before_handoff=None
        retired=None
        old_file=arguments[0]["checkpoint_directory"]/persistent.FILENAME
        new_file=arguments[1]["checkpoint_directory"]/persistent.FILENAME
        a={(0,1),(1,2),(2,3),(3,0)}
        b={(0,2),(1,3),(2,0),(3,1)}
        for i in range(16):
            edges=a if i<5 or 8<=i<12 else b
            for kind,values in (("relation",relation_rows(edges)),("behavior",[1,2,4,5])):
                packet=op.observation_packet_template(frozen,stream=kind,wave_id=f"w{i}")
                packet.update(source_revision=f"{kind}-{i}",actor_status=["PRESENT"]*4,measurements=values)
                call("submit",{"request":request(f"{kind}-{i}","submit",
                    at(7*(i+1),.5 if kind=="relation" else 1),packet)})
            closed=call("submit",{"request":request(f"close-{i}","advance",at(7*(i+1),2))})["receipt"]
            pins.append({"schema":CURSOR,**{k:closed[k] for k in
                ("protocol_hash","sequence","checkpoint_hash")}})
            if i==3:
                tiny={**supervised,"checkpoint_directory":root/"tiny",
                    "checkpoint_budget_bytes":windows.MANIFEST_LIMIT+2*windows.MIN_WINDOW_BYTES}
                with windows.open_network_window_supervisor(**tiny,mode="initialize") as limited:
                    filename=tiny["checkpoint_directory"]/"window-0"/persistent.FILENAME
                    unchanged=filename.read_bytes()
                    with self.assertRaisesRegex(ValueError,"exceeds byte budget"):
                        limited.refresh(cursors=pins[:])
                    self.assertEqual(filename.read_bytes(),unchanged)
            if i==9:
                coordinated.close()
                coordinator=coordinated.enter_context(windows.open_network_window_supervisor(
                    **supervised,mode="resume"))
                old=first.enter_context(persistent.open_persistent_network_forecast_consumer(
                    **arguments[0],mode="resume"))
                with (patch.object(network,"_artifact",side_effect=AssertionError("draining cannot issue")),
                        patch.object(network,"_score_horizon",wraps=network._score_horizon) as scoring):
                    old_report=old.refresh(cursors=pins[:])
                self.assertEqual(scoring.call_count,2)
            elif i<=10:
                old_report=old.refresh(cursors=pins[:])
            if i==3:
                self.assertEqual(old.window_phase,"ISSUING")
            if i==7:
                self.assertEqual(old.window_phase,"DRAINING")
                before_handoff=deepcopy(old_report)
                self.assertEqual([h["scored_origin_count"] for h in old_report["lifecycle"]["horizons"]],[4,3,2])
            if i==8:
                new=second.enter_context(persistent.open_persistent_network_forecast_consumer(
                    **arguments[1],mode="initialize"))
                self.assertEqual(new.window_phase,"WARMUP")
            if i>=8:
                new_report=new.refresh(cursors=pins[:])
                self.assertEqual(new_report["sampled_head"],pins[-1])
                if i<=10:
                    self.assertEqual(old_report["sampled_head"],new_report["sampled_head"])
                    for former,now in zip(before_handoff["lifecycle"]["folds"],old_report["lifecycle"]["folds"]):
                        self.assertEqual(former["forecast"],now["forecast"])
                        for target,later in zip(former["targets"],now["targets"]):
                            if target["score"] is not None:
                                self.assertEqual(target["score"],later["score"])
                if i==8:
                    self.assertEqual(new.window_phase,"ISSUING")
                    initial=new_report["lifecycle"]["folds"][0]["forecast"]
                    self.assertEqual(initial["origin_wave_id"],"w8")
                    self.assertEqual(initial["study_plan_hash"],arguments[1]["lifecycle_plan"]["plan_hash"])
                    self.assertTrue(all(e["decision"]["status"]=="INITIALIZE" for e in initial["horizons"]))
                    self.assertTrue(all(e["recovery"]["decision"]["status"]=="INITIALIZE"
                        for e in initial["horizons"]))
                    self.assertTrue(all(h["scored_origin_count"]==0 for h in new_report["lifecycle"]["horizons"]))
                    self.assertEqual([h["scored_origin_count"] for h in old_report["lifecycle"]["horizons"]],[5,4,3])
                    first.close()
                    self.assertEqual(old.window_phase,"CLOSED")
                    self.assertFalse(old._forecasts)
                    self.assertFalse(old._selected)
                    self.assertIsNone(old._state)
                if i==10:
                    self.assertEqual(old.window_phase,"COMPLETE")
                    retired=deepcopy(old_report)
                    self.assertEqual([h["scored_origin_count"] for h in retired["lifecycle"]["horizons"]],[5,5,5])
                    first.close()
                    self.assertEqual(old.window_phase,"CLOSED")
                    self.assertFalse(old._scores)
                    self.assertFalse(old._lifecycle.tracker.recovery.archives)
                    self.assertFalse(old._commits)
                    self.assertFalse(old._replay_cache.entries)
                    retired_bytes=old_file.read_bytes()
                if i>10:
                    self.assertEqual(old_file.read_bytes(),retired_bytes)
            with patch("sociolab.observation_alignment.call_observation_service",
                    wraps=call_observation_service) as sampled:
                joint=coordinator.refresh(cursors=pins[:])
            self.assertEqual(sampled.call_count,1)
            self.assertEqual(joint["sampled_head"],pins[-1])
            self.assertLessEqual(joint["checkpoint_bytes"],joint["checkpoint_budget_bytes"])
            actual=sum(p.stat().st_size for p in supervised["checkpoint_directory"].rglob("*.json"))
            self.assertEqual(joint["checkpoint_bytes"],actual)
            self.assertEqual(joint["active_window_count"],(int(3<=i<10)+int(8<=i<15)))
            for j,row in enumerate(joint["windows"]):
                if j==0 and 3<=i<=10:
                    self.assertEqual(row["report"],old_report)
                elif j==1 and 8<=i<=15:
                    self.assertEqual(row["report"],new_report)
                else:
                    self.assertIsNone(row["report"])
                if (j==0 and i>10):
                    self.assertEqual(row["phase"],"COMPLETE")
                    self.assertEqual(row["report_hash"],retired["result_hash"])
            if i==10:
                retired_supervised=(supervised["checkpoint_directory"]/"window-0"/persistent.FILENAME).read_bytes()
            if i>10:
                self.assertEqual((supervised["checkpoint_directory"]/"window-0"/persistent.FILENAME).read_bytes(),
                    retired_supervised)
        coordinated.close()
        coordinator=coordinated.enter_context(windows.open_network_window_supervisor(
            **supervised,mode="resume"))
        with patch.object(persistent,"_expand_report",side_effect=AssertionError("retired expansion")):
            joint=coordinator.refresh(cursors=pins[:])
        self.assertEqual(joint["active_window_count"],0)
        self.assertEqual([w["report_hash"] for w in joint["windows"]],
            [retired["result_hash"],new_report["result_hash"]])
        self.assertEqual(new.window_phase,"COMPLETE")
        self.assertEqual([h["scored_origin_count"] for h in new_report["lifecycle"]["horizons"]],[5,5,5])
        owners={}
        cross_window=[]
        for plan,report in zip(plans,(retired,new_report)):
            self.assertEqual(report["plan_hash"],plan["plan_hash"])
            for fold in report["lifecycle"]["folds"]:
                origin=fold["origin_wave_id"]
                self.assertNotIn(origin,owners)
                forecast=fold["forecast"]
                owners[origin]=forecast["forecast_hash"]
                self.assertEqual(forecast["forecast_plan_hash"],plan["plan_hash"])
                for target in fold["targets"]:
                    score=target["score"]
                    index=forecast["origin_wave_index"]+target["horizon"]
                    self.assertEqual(score["forecast_hash"],forecast["forecast_hash"])
                    self.assertEqual(score["target_cursor"],pins[index])
                    if forecast["origin_wave_index"]<8<=index:
                        cross_window.append((origin,target["horizon"]))
        self.assertEqual(len(owners),10)
        self.assertEqual(len(cross_window),6)
        self.assertEqual(set(cross_window),{("w5",3),("w6",2),("w6",3),
            ("w7",1),("w7",2),("w7",3)})
        second.close()
        self.assertEqual(new.window_phase,"CLOSED")
        # A separate registered successor extends the research sequence
        # beyond the real 16-wave bridge limit, without merging sources.
        coordinated.close()
        successor_spec=protocol()
        successor_spec["study_id"]="voluntary-task-renewal"
        successor_spec["registered_at"]=at(113)
        successor_spec["authorization"]["decision_at"]=at(113)
        successor_spec["authorization"]["decision_ref"]="synthetic:renewal"
        successor_spec["retention_until"]=at(200)
        successor_spec["actors"]=[f"p-{i:016x}" for i in range(5,9)]
        successor_spec["relation"]["instrument_revision"]="relation-v2"
        successor_spec["waves"]=[{"wave_id":f"w{i}","time_index":i,
            "observed_at":at(7*(17+i)),"receipt_deadline":at(7*(17+i),2)} for i in range(10)]
        successor_frozen=op.freeze_observation_protocol(successor_spec)
        renewal_plan=renewal.freeze_network_protocol_renewal(frozen,successor_frozen,
            authorization_ref="synthetic-live-native-renewal")
        self.assertFalse(renewal_plan["declaration_matches"]["actors"])
        self.assertFalse(renewal_plan["declaration_matches"]["relation"])
        self.assertFalse(renewal_plan["cross_protocol_comparability_established"])
        overlapping=deepcopy(successor_spec)
        overlapping["registered_at"]=at(100)
        overlapping["authorization"]["decision_at"]=at(100)
        overlapping["waves"]=[{"wave_id":f"w{i}","time_index":i,
            "observed_at":at(105+7*i),"receipt_deadline":at(105+7*i,2)} for i in range(10)]
        with self.assertRaisesRegex(ValueError,"follow the predecessor"):
            renewal.freeze_network_protocol_renewal(frozen,op.freeze_observation_protocol(overlapping),
                authorization_ref="synthetic-live-native-renewal")
        successor_path=root/"successor-observations"
        successor_address=root/"successor.sock"
        receipts.initialize_observation_store(successor_path,successor_frozen)
        successor_child,successor_call=self._serve(successor_path,successor_address)
        successor_plans=network.freeze_network_forecast_windows(successor_frozen,
            initial_history_waves=2,horizons=[1],origin_counts=[4,4])
        successor_monitors=[]
        successor_lifecycles=[]
        for index,plan in enumerate(successor_plans):
            monitor=network.freeze_network_monitor_plan(plan,reference_origins=2,rolling_origins=2,
                **evidence["selected_monitor_policy"]["thresholds"])
            successor_monitors.append(monitor)
            successor_lifecycles.append(lifecycle.freeze_network_model_lifecycle_plan(plan,monitor,
                monitor_policy=evidence["selected_monitor_policy"],recovery_policy=evidence["selected_recovery_policy"],
                authorization_ref=f"synthetic-live-renewal-{index}",rolling_history_waves=2,
                minimum_known_pairs_per_state=8,minimum_refit_gap_waves=2))
        successor_config={"path":successor_path,"address":successor_address,
            "window_plans":successor_plans,"monitor_plans":successor_monitors,
            "lifecycle_plans":successor_lifecycles,"checkpoint_directory":root/"successor-checkpoints",
            "key_path":key,"checkpoint_budget_bytes":8*1024*1024}
        linked={"renewal_plans":[renewal_plan],"generations":[supervised,successor_config],
            "predecessor_cursors":[pins[:]],"generation_limit":3,"chain_budget_bytes":24*1024*1024}
        with self.assertRaisesRegex(ValueError,"all predecessor deadline pins"):
            with renewal.open_network_protocol_renewal(**{**linked,"predecessor_cursors":[pins[:-1]]},
                    mode="initialize"):
                self.fail("incomplete predecessor handoff")
        renew_stack=ExitStack()
        self.addCleanup(renew_stack.close)
        session=renew_stack.enter_context(renewal.open_network_protocol_renewal(**linked,mode="initialize"))
        initial=session.refresh(cursors=[])
        self.assertEqual(initial["successor"]["sampled_head"]["sequence"],0)
        self.assertEqual(initial["handoffs"][0]["predecessor_report_hashes"],
            [retired["result_hash"],new_report["result_hash"]])
        old_files={p:p.read_bytes() for p in supervised["checkpoint_directory"].rglob("*.json")}
        successor_pins=[]
        successor_forecasts={}
        successor_scores={}
        for i in range(10):
            for kind,values in (("relation",relation_rows(a if i<5 else b)),("behavior",[1,2,4,5])):
                successor_packet=op.observation_packet_template(successor_frozen,stream=kind,wave_id=f"w{i}")
                successor_packet.update(source_revision=f"{kind}-{i}",actor_status=["PRESENT"]*4,measurements=values)
                successor_call("submit",{"request":request(f"{kind}-{i}","submit",
                    at(7*(17+i),.5 if kind=="relation" else 1),successor_packet)})
            successor_receipt=successor_call("submit",{"request":request(f"close-{i}","advance",
                at(7*(17+i),2))})["receipt"]
            successor_pins.append({"schema":CURSOR,**{k:successor_receipt[k] for k in
                ("protocol_hash","sequence","checkpoint_hash")}})
            if i==5:
                renew_stack.close()
                with self.assertRaisesRegex(ValueError,"registration, owner or runtime mismatch"):
                    with windows.open_network_window_supervisor(**successor_config,mode="resume"):
                        self.fail("linked successor resumed without predecessor")
                session=renew_stack.enter_context(renewal.open_network_protocol_renewal(**linked,mode="resume"))
            linked_report=session.refresh(cursors=successor_pins[:])
            self.assertEqual(linked_report["handoffs"],initial["handoffs"])
            self.assertEqual(linked_report["ancestors"][0]["sampled_head"],pins[-1])
            self.assertEqual(linked_report["resident_ancestor_readers"],0)
            self.assertIsNone(session.owners[0].reader._state)
            self.assertEqual(linked_report["successor"]["sampled_head"],successor_pins[-1])
            self.assertFalse(linked_report["cross_protocol_forecast_or_score"])
            for row in linked_report["successor"]["windows"]:
                if row["report"] is None:
                    continue
                for fold in row["report"]["lifecycle"]["folds"]:
                    forecast=fold["forecast"]
                    if forecast is None:
                        continue
                    identity=(row["plan_hash"],fold["origin_wave_id"])
                    self.assertEqual(forecast["issuance_head"]["protocol_hash"],successor_frozen["protocol_hash"])
                    self.assertNotIn(forecast["forecast_hash"],owners.values())
                    if identity in successor_forecasts:
                        self.assertEqual(forecast,successor_forecasts[identity])
                    else:
                        successor_forecasts[identity]=deepcopy(forecast)
                    if fold["origin_wave_id"] in ("w1","w5"):
                        self.assertEqual(forecast["horizons"][0]["recovery"]["decision"]["status"],"INITIALIZE")
                    for target in fold["targets"]:
                        if target["score"] is not None:
                            score=target["score"]
                            self.assertEqual(score["forecast_hash"],forecast["forecast_hash"])
                            self.assertEqual(score["target_cursor"],
                                successor_pins[forecast["origin_wave_index"]+target["horizon"]])
                            if identity in successor_scores:
                                self.assertEqual(score,successor_scores[identity])
                            successor_scores[identity]=deepcopy(score)
            self.assertEqual({p:p.read_bytes() for p in old_files},old_files)
        self.assertEqual(len(successor_forecasts),8)
        self.assertEqual(len(successor_scores),8)
        self.assertTrue(all(w["phase"]=="COMPLETE" for w in linked_report["successor"]["windows"]))
        successor_files={p:p.read_bytes() for p in successor_config["checkpoint_directory"].rglob("*.json")}
        renew_stack.close()
        # Append a third distinct protocol under the originally reserved
        # chain policy. Reuse the canonical supervisor and edge registration.
        third_spec=deepcopy(successor_spec)
        third_spec["study_id"]="voluntary-task-third"
        third_spec["registered_at"]=at(183)
        third_spec["authorization"]["decision_at"]=at(183)
        third_spec["authorization"]["decision_ref"]="synthetic:third"
        third_spec["retention_until"]=at(270)
        third_spec["actors"]=[f"p-{i:016x}" for i in range(9,13)]
        third_spec["relation"]["instrument_revision"]="relation-v3"
        third_spec["waves"]=[{"wave_id":f"w{i}","time_index":i,
            "observed_at":at(7*(27+i)),"receipt_deadline":at(7*(27+i),2)} for i in range(10)]
        third_frozen=op.freeze_observation_protocol(third_spec)
        next_plan=renewal.freeze_network_protocol_renewal(successor_frozen,third_frozen,
            authorization_ref="synthetic-live-native-third")
        third_path=root/"third-observations"
        third_address=root/"third.sock"
        receipts.initialize_observation_store(third_path,third_frozen)
        third_child,third_call=self._serve(third_path,third_address)
        third_plans=network.freeze_network_forecast_windows(third_frozen,
            initial_history_waves=2,horizons=[1],origin_counts=[4,4])
        third_monitors=[]
        third_lifecycles=[]
        for index,plan in enumerate(third_plans):
            monitor=network.freeze_network_monitor_plan(plan,reference_origins=2,rolling_origins=2,
                **evidence["selected_monitor_policy"]["thresholds"])
            third_monitors.append(monitor)
            third_lifecycles.append(lifecycle.freeze_network_model_lifecycle_plan(plan,monitor,
                monitor_policy=evidence["selected_monitor_policy"],recovery_policy=evidence["selected_recovery_policy"],
                authorization_ref=f"synthetic-live-third-{index}",rolling_history_waves=2,
                minimum_known_pairs_per_state=8,minimum_refit_gap_waves=2))
        third_config={"path":third_path,"address":third_address,
            "window_plans":third_plans,"monitor_plans":third_monitors,"lifecycle_plans":third_lifecycles,
            "checkpoint_directory":root/"third-checkpoints","key_path":key,
            "checkpoint_budget_bytes":8*1024*1024}
        chain={**linked,"renewal_plans":[renewal_plan,next_plan],
            "generations":[supervised,successor_config,third_config],
            "predecessor_cursors":[pins[:],successor_pins[:]]}
        with self.assertRaisesRegex(ValueError,"generation capacity"):
            with renewal.open_network_protocol_renewal(**{**chain,"generation_limit":2},mode="initialize"):
                self.fail("generation capacity exceeded")
        with self.assertRaisesRegex(ValueError,"chain byte budget"):
            with renewal.open_network_protocol_renewal(**{**chain,"chain_budget_bytes":16*1024*1024},
                    mode="initialize"):
                self.fail("chain budget exceeded")
        # Increasing the policy at append would change the authenticated
        # second-generation binding; it must not silently become larger.
        with self.assertRaisesRegex(ValueError,"registration, owner or runtime mismatch"):
            with renewal.open_network_protocol_renewal(**{**chain,"chain_budget_bytes":32*1024*1024},
                    mode="initialize"):
                self.fail("changed chain budget admitted")
        with self.assertRaisesRegex(ValueError,"registration, owner or runtime mismatch"):
            with renewal.open_network_protocol_renewal(renewal_plans=[next_plan],
                    generations=[successor_config,third_config],predecessor_cursors=[successor_pins[:]],
                    generation_limit=3,chain_budget_bytes=24*1024*1024,mode="initialize"):
                self.fail("truncated ancestry admitted")
        session=renew_stack.enter_context(renewal.open_network_protocol_renewal(**chain,mode="initialize"))
        chain_initial=session.refresh(cursors=[])
        self.assertEqual(chain_initial["generation_count"],3)
        self.assertEqual(chain_initial["handoffs"][0],initial["handoffs"][0])
        self.assertEqual(chain_initial["handoffs"][1]["predecessor_report_hashes"],
            [w["report_hash"] for w in linked_report["successor"]["windows"]])
        # The second ancestor now has a durable index in its existing
        # manifest; no retired prediction file was rewritten.
        successor_manifest=successor_config["checkpoint_directory"]/windows.FILENAME
        self.assertNotEqual(successor_manifest.read_bytes(),successor_files[successor_manifest])
        successor_files[successor_manifest]=successor_manifest.read_bytes()
        for filename,raw in successor_files.items():
            self.assertEqual(filename.read_bytes(),raw)
        third_pins=[]
        third_forecasts={}
        third_scores={}
        prior_hashes=set(owners.values())|{f["forecast_hash"] for f in successor_forecasts.values()}
        root_head=pins[-1]
        unchanged_ancestor_checks=0
        changed_ancestor_replays=0
        replayed_ancestor_receipts=0
        for i in range(10):
            for kind,values in (("relation",relation_rows(b if i<5 else a)),("behavior",[1,2,4,5])):
                third_packet=op.observation_packet_template(third_frozen,stream=kind,wave_id=f"w{i}")
                third_packet.update(source_revision=f"{kind}-{i}",actor_status=["PRESENT"]*4,measurements=values)
                third_call("submit",{"request":request(f"{kind}-{i}","submit",
                    at(7*(27+i),.5 if kind=="relation" else 1),third_packet)})
            third_receipt=third_call("submit",{"request":request(f"close-{i}","advance",
                at(7*(27+i),2))})["receipt"]
            third_pins.append({"schema":CURSOR,**{k:third_receipt[k] for k in
                ("protocol_hash","sequence","checkpoint_hash")}})
            if i==3:
                # One genuine late, unpinned ancestor receipt changes the
                # live head. Retired prediction identity is not rewritten.
                late=call("submit",{"request":request("archive-tail","advance",at(114))})["receipt"]
                root_head={"schema":CURSOR,**{k:late[k] for k in
                    ("protocol_hash","sequence","checkpoint_hash")}}
            if i==5:
                renew_stack.close()
                with patch.object(receipts,"_replay_paths",wraps=receipts._replay_paths) as restarted:
                    session=renew_stack.enter_context(renewal.open_network_protocol_renewal(**chain,mode="resume"))
                replay_roots={c.args[0][0].parent for c in restarted.call_args_list}
                self.assertEqual(replay_roots,set())
                self.assertTrue(all(gate.verified for gate in session.gates))
            with (patch("sociolab.observation_alignment.call_observation_service",
                    wraps=call_observation_service) as sampled,
                    patch.object(receipts,"_replay_paths",wraps=receipts._replay_paths) as replayed):
                chain_report=session.refresh(cursors=third_pins[:])
            self.assertEqual(sampled.call_count,3)
            self.assertEqual(chain_report["handoffs"],chain_initial["handoffs"])
            self.assertEqual([x["sampled_head"] for x in chain_report["ancestors"]],
                [root_head,successor_pins[-1]])
            ancestor_replays=[c for c in replayed.call_args_list
                if c.args[0][0].parent in (path,successor_path)]
            modes=[x["governance_verification"] for x in chain_report["ancestors"]]
            counts=[x["replayed_receipt_count"] for x in chain_report["ancestors"]]
            if i==3:
                self.assertEqual(modes,["EXACT_REPLAY","UNCHANGED_HEAD"])
                self.assertEqual(len(ancestor_replays),1)
                self.assertEqual(ancestor_replays[0].args[0][0].parent,path)
                self.assertEqual(counts,[len(ancestor_replays[0].args[0]),0])
                self.assertEqual(counts,[root_head["sequence"]+1,0])
                manifest=supervised["checkpoint_directory"]/windows.FILENAME
                self.assertNotEqual(manifest.read_bytes(),old_files[manifest])
                old_files[manifest]=manifest.read_bytes()
                changed_ancestor_replays+=1
            else:
                self.assertEqual(modes,["UNCHANGED_HEAD","UNCHANGED_HEAD"])
                self.assertEqual(counts,[0,0])
                self.assertEqual(ancestor_replays,[])
            unchanged_ancestor_checks+=modes.count("UNCHANGED_HEAD")
            replayed_ancestor_receipts+=sum(counts)
            self.assertEqual(chain_report["successor"]["sampled_head"],third_pins[-1])
            self.assertEqual(chain_report["reserved_checkpoint_bytes"],24*1024*1024)
            actual=sum(p.stat().st_size for config in chain["generations"]
                for p in config["checkpoint_directory"].rglob("*.json"))
            self.assertEqual(chain_report["checkpoint_bytes"],actual)
            self.assertLessEqual(actual,chain_report["chain_budget_bytes"])
            for ancestor in session.owners[:-1]:
                self.assertFalse(ancestor.owners)
                self.assertIsNone(ancestor.reader._state)
                self.assertFalse(ancestor.reader._selected)
                self.assertFalse(ancestor.reader._commits)
                self.assertFalse(ancestor.reader._replay_cache.entries)
            for row in chain_report["successor"]["windows"]:
                if row["report"] is None:
                    continue
                for fold in row["report"]["lifecycle"]["folds"]:
                    forecast=fold["forecast"]
                    if forecast is None:
                        continue
                    identity=(row["plan_hash"],fold["origin_wave_id"])
                    self.assertEqual(forecast["issuance_head"]["protocol_hash"],third_frozen["protocol_hash"])
                    self.assertNotIn(forecast["forecast_hash"],prior_hashes)
                    if identity in third_forecasts:
                        self.assertEqual(forecast,third_forecasts[identity])
                    third_forecasts[identity]=deepcopy(forecast)
                    if fold["origin_wave_id"] in ("w1","w5"):
                        self.assertEqual(forecast["horizons"][0]["recovery"]["decision"]["status"],"INITIALIZE")
                    for target in fold["targets"]:
                        if target["score"] is None:
                            continue
                        score=target["score"]
                        self.assertEqual(score["forecast_hash"],forecast["forecast_hash"])
                        self.assertEqual(score["target_cursor"],
                            third_pins[forecast["origin_wave_index"]+target["horizon"]])
                        if identity in third_scores:
                            self.assertEqual(score,third_scores[identity])
                        third_scores[identity]=deepcopy(score)
            self.assertEqual({p:p.read_bytes() for p in old_files},old_files)
            self.assertEqual({p:p.read_bytes() for p in successor_files},successor_files)
        self.assertEqual(len(third_forecasts),8)
        self.assertEqual(len(third_scores),8)
        self.assertTrue(all(w["phase"]=="COMPLETE" for w in chain_report["successor"]["windows"]))
        third_files={p:p.read_bytes() for p in third_config["checkpoint_directory"].rglob("*.json")}
        self.assertEqual(unchanged_ancestor_checks,19)
        self.assertEqual(changed_ancestor_replays,1)
        # An unchanged sequence with a contradictory receipt must not use
        # the archive or proceed to any descendant. This is a response
        # fault injection, not a second source admission path.
        def contradictory(address,method,params,**kwargs):
            response=call_observation_service(address,method,params,**kwargs)
            if address==supervised["address"] and method=="head":
                response=deepcopy(response)
                response["receipt"]["withdrawal_seen"]=True
            return response
        with (patch("sociolab.observation_alignment.call_observation_service",
                side_effect=contradictory) as sampled,
                patch.object(receipts,"_replay_paths",side_effect=AssertionError("contradictory replay")),
                self.assertRaisesRegex(ValueError,"receipt differs at unchanged sequence")):
            session.refresh(cursors=third_pins[:])
        self.assertEqual(sampled.call_count,1)
        self.assertTrue(session.failed)
        self.assertEqual({p:p.read_bytes() for p in old_files},old_files)
        self.assertEqual({p:p.read_bytes() for p in successor_files},successor_files)
        self.assertEqual({p:p.read_bytes() for p in third_files},third_files)
        renew_stack.close()
        # Measure actual stable-state verification work on the same
        # completed tip and the same two ancestor journals in both
        # authority modes. No timing threshold or additional data fixture.
        archive_paths=receipts._paths(path)+receipts._paths(successor_path)
        archive_bytes=sum(p.stat().st_size for p in archive_paths)
        rounds=8
        def measure_governance(owner,expected_ipc,expected_hashes):
            warm=owner.refresh(cursors=third_pins[:])
            samples=[]
            files_hashed=0
            bytes_hashed=0
            ipc_calls=0
            with (patch.object(renewal,"_file_hash",wraps=renewal._file_hash) as hashed,
                    patch.object(receipts,"_read_checkpoint",
                        side_effect=AssertionError("stable archive decoded a receipt")),
                    patch.object(receipts,"_replay_paths",
                        side_effect=AssertionError("stable archive replayed receipts")),
                    patch("sociolab.observation_alignment.call_observation_service",
                        wraps=call_observation_service) as sampled):
                for _ in range(rounds):
                    before_hashes=hashed.call_count
                    before_ipc=sampled.call_count
                    started=perf_counter_ns()
                    result=owner.refresh(cursors=third_pins[:])
                    samples.append(perf_counter_ns()-started)
                    self.assertEqual(result,warm)
                    self.assertEqual(hashed.call_count-before_hashes,expected_hashes)
                    self.assertEqual(sampled.call_count-before_ipc,expected_ipc)
                    self.assertEqual([x["replayed_receipt_count"] for x in result["ancestors"]],[0,0])
                files_hashed=hashed.call_count
                bytes_hashed=sum(c.args[0].stat().st_size for c in hashed.call_args_list)
                ipc_calls=sampled.call_count
            return {"rounds":rounds,"elapsed_ns":samples,"minimum_ns":min(samples),
                "median_ns":(sorted(samples)[rounds//2-1]+sorted(samples)[rounds//2])//2,
                "maximum_ns":max(samples),"ipc_calls":ipc_calls,
                "receipt_files_hashed":files_hashed,"receipt_bytes_hashed":bytes_hashed,
                "receipt_json_decodes":0,"semantic_receipt_replays":0}
        session=renew_stack.enter_context(renewal.open_network_protocol_renewal(**chain,mode="resume"))
        live_metrics=measure_governance(session,3,0)
        self.assertEqual(live_metrics["receipt_bytes_hashed"],0)
        renew_stack.close()
        # Explicitly select locked local journals for both ancestors. A
        # live writer must reject the lock rather than trigger a fallback.
        offline={**chain,"generations":[{**supervised,"address":None},
            {**successor_config,"address":None},third_config]}
        with self.assertRaisesRegex(ValueError,"already in use"):
            with renewal.open_network_protocol_renewal(**offline,mode="resume"):
                self.fail("locked archive admitted while writer active")
        call("shutdown",{})
        out,err=child.communicate(timeout=20)
        self.assertEqual(child.returncode,0,(out,err))
        successor_call("shutdown",{})
        out,err=successor_child.communicate(timeout=20)
        self.assertEqual(successor_child.returncode,0,(out,err))
        # On process reopen authenticate the old manifest and exact local
        # bytes, without a historical model/timeline replay or IPC call.
        with (patch.object(receipts,"_replay_paths",side_effect=AssertionError("archive replay")),
                patch.object(receipts,"_read_checkpoint",side_effect=AssertionError("archive decode")),
                patch.object(renewal,"_file_hash",wraps=renewal._file_hash) as cold_hashes,
                patch("sociolab.observation_alignment.call_observation_service",
                    wraps=call_observation_service) as sampled):
            started=perf_counter_ns()
            session=renew_stack.enter_context(renewal.open_network_protocol_renewal(**offline,mode="resume"))
            cold_open_ns=perf_counter_ns()-started
        self.assertEqual(sampled.call_count,0)
        self.assertEqual(cold_hashes.call_count,len(archive_paths))
        with (patch("sociolab.observation_alignment.call_observation_service",
                wraps=call_observation_service) as sampled,
                patch.object(receipts,"_replay_paths",wraps=receipts._replay_paths) as replayed):
            archive_report=session.refresh(cursors=third_pins[:])
        self.assertEqual(sampled.call_count,1)
        self.assertEqual([x["governance_source"] for x in archive_report["ancestors"]],
            ["LOCKED_JOURNAL","LOCKED_JOURNAL"])
        self.assertEqual([x["replayed_receipt_count"] for x in archive_report["ancestors"]],[0,0])
        self.assertTrue(all(c.args[0][0].parent==third_path for c in replayed.call_args_list))
        self.assertEqual(archive_report["handoffs"],chain_report["handoffs"])
        self.assertEqual(archive_report["checkpoint_bytes"],chain_report["checkpoint_bytes"])
        locked_metrics=measure_governance(session,1,len(archive_paths))
        self.assertEqual(locked_metrics["receipt_bytes_hashed"],rounds*archive_bytes)
        self.assertEqual({p:p.read_bytes() for p in old_files},old_files)
        self.assertEqual({p:p.read_bytes() for p in successor_files},successor_files)
        self.assertEqual({p:p.read_bytes() for p in third_files},third_files)
        # A byte-only modification leaves the JSON content hash intact
        # but violates the authenticated receipt-file index. Fail before
        # reaching the live tip, then restore the private synthetic fixture.
        renew_stack.close()
        historical=path/"00000001.json"
        raw=historical.read_bytes()
        historical.write_bytes(raw+b"\n")
        try:
            with (patch("sociolab.observation_alignment.call_observation_service",
                    side_effect=AssertionError("tampered archive reached tip")),
                    self.assertRaisesRegex(ValueError,"archived receipt prefix differs")):
                with renewal.open_network_protocol_renewal(**offline,mode="resume"):
                    self.fail("tampered archive admitted")
        finally:
            historical.write_bytes(raw)
        session=renew_stack.enter_context(renewal.open_network_protocol_renewal(**offline,mode="resume"))
        # Submit a real withdrawal using the sole source writer, stop it
        # again, and let the locked archive path discover the new head.
        child,call=self._serve(path,address)
        # Both checkpoints have the same withdrawal scope, including the
        # retired window. Revisit each on source withdrawal before expansion.
        prior=next(slot["active_packet_hash"] for slot in closed["slots"]
            if slot["wave_id"]=="w15" and slot["stream"]=="behavior")
        withdrawn={**packet,"source_revision":"behavior-15-withdrawn",
            "actor_status":["WITHDRAWN","PRESENT","PRESENT","PRESENT"],"measurements":[None,2,4,5]}
        call("submit",{"request":request("withdraw","revise",at(115),withdrawn,
            predecessor=prior,review="synthetic-review:withdrawal")})
        call("shutdown",{})
        out,err=child.communicate(timeout=20)
        self.assertEqual(child.returncode,0,(out,err))
        # Interrupt the second coordinated tombstone after the first is
        # committed. Resume must finish the withdrawal without expanding any
        # derived state or republishing the first tombstone.
        def interrupt(root,filename,envelope,**kwargs):
            if root.name=="window-1" and envelope["payload"]["withdrawn"]:
                raise OSError("injected coordinated withdrawal failure")
            return original_write(root,filename,envelope,**kwargs)
        original_write=persistent._write_checkpoint
        with (patch.object(persistent,"_expand_report",side_effect=AssertionError("withdrawn expansion")),
                patch.object(persistent,"_write_checkpoint",side_effect=interrupt),
                self.assertRaisesRegex(OSError,"coordinated withdrawal failure")):
            session.refresh(cursors=third_pins[:])
        self.assertTrue(session.failed)
        self.assertTrue(all(owner.closed for owner in session.owners))
        self.assertEqual({p:p.read_bytes() for p in successor_files},successor_files)
        self.assertEqual({p:p.read_bytes() for p in third_files},third_files)
        renew_stack.close()
        tombstone_path=supervised["checkpoint_directory"]/"window-0"/persistent.FILENAME
        first_tombstone=tombstone_path.read_bytes()
        self.assertTrue(json.loads(first_tombstone)["payload"]["withdrawn"])
        coordinated.close()
        # Resume the source writer only for the pre-existing standalone
        # withdrawal acceptance. The linked path above discovered it offline.
        child,call=self._serve(path,address)
        coordinator=coordinated.enter_context(windows.open_network_window_supervisor(
            **supervised,mode="resume"))
        with (patch.object(persistent,"_expand_report",side_effect=AssertionError("withdrawn expansion")),
                self.assertRaisesRegex(ValueError,"withdrawal requires governance review")):
            coordinator.refresh(cursors=pins[:])
        self.assertEqual(tombstone_path.read_bytes(),first_tombstone)
        for i in range(2):
            payload=json.loads((supervised["checkpoint_directory"]/f"window-{i}"/
                persistent.FILENAME).read_text(encoding="utf-8"))["payload"]
            self.assertTrue(payload["withdrawn"])
            self.assertEqual(payload["epochs"],{})
            self.assertIsNone(payload["report"])
        coordinated.close()
        with self.assertRaisesRegex(ValueError,"withdrawal requires governance review"):
            with windows.open_network_window_supervisor(**supervised,mode="resume"):
                self.fail("withdrawn supervisor resumed")
        # The predecessor is now withdrawn; renewal cannot be resumed.
        # Its distinct successor is not erased on inferred actor identity.
        with (patch.object(persistent,"_expand_report",side_effect=AssertionError("withdrawn expansion")),
                self.assertRaisesRegex(ValueError,"withdrawal requires governance review")):
            with renewal.open_network_protocol_renewal(**offline,mode="resume"):
                self.fail("withdrawn ancestor admitted a descendant")
        self.assertEqual({p:p.read_bytes() for p in successor_files},successor_files)
        self.assertEqual({p:p.read_bytes() for p in third_files},third_files)
        third_call("shutdown",{})
        out,err=third_child.communicate(timeout=20)
        self.assertEqual(third_child.returncode,0,(out,err))
        for index,filename in enumerate((old_file,new_file)):
            with persistent.open_persistent_network_forecast_consumer(
                    **arguments[index],mode="resume") as revoked:
                with (patch.object(persistent,"_expand_report",side_effect=AssertionError("withdrawn expansion")),
                        self.assertRaisesRegex(ValueError,"withdrawal requires governance review")):
                    revoked.refresh(cursors=pins[:11] if index==0 else pins[:])
                self.assertEqual(revoked.window_phase,"WITHDRAWN")
            payload=json.loads(filename.read_text(encoding="utf-8"))["payload"]
            self.assertTrue(payload["withdrawn"])
            self.assertEqual(payload["epochs"],{})
            self.assertIsNone(payload["report"])
        print("NETWORK_ARCHIVE_PERFORMANCE_JSON="+json.dumps({
            "archive_receipt_count":len(archive_paths),"archive_receipt_bytes":archive_bytes,
            "live":live_metrics,"locked":locked_metrics,
            "locked_cold_open_ns":cold_open_ns,
            "locked_cold_receipt_files_hashed":cold_hashes.call_count,
            "locked_cold_receipt_json_decodes":0,"locked_cold_semantic_replays":0,
            "retired_checkpoint_bytes_unchanged":True,
            "actual_locked_withdrawal_blocked_tip":True,
            "timing_scope":"instrumented_completed_three_generation_fixture"},sort_keys=True),flush=True)
        print("NETWORK_DURABLE_GOVERNANCE_JSON="+json.dumps({
            "durable_restart_ancestor_replays":0,"locked_archive_ancestor_ipc_calls":0,
            "locked_archive_ancestor_replays":0,"live_tip_samples":1,
            "active_archive_writer_rejected":True,"archived_byte_tamper_rejected":True,
            "offline_new_withdrawal_blocked_tip":True,
            "chain_checkpoint_bytes":archive_report["checkpoint_bytes"],
            "descendant_files_preserved":True},sort_keys=True),flush=True)
        print("NETWORK_ARCHIVED_GOVERNANCE_JSON="+json.dumps({
            "unchanged_ancestor_checks":unchanged_ancestor_checks,
            "changed_ancestor_replays":changed_ancestor_replays,
            "replayed_ancestor_receipts":replayed_ancestor_receipts,
            "zero_replay_on_unchanged_head":True,"authenticated_index_after_restart":True,
            "same_sequence_contradiction_rejected":True,
            "actual_ancestor_withdrawal_blocked_tip":True,
            "resident_ancestor_readers":0},sort_keys=True),flush=True)
        print("NETWORK_PROTOCOL_CHAIN_JSON="+json.dumps({
            "generation_count":3,"wave_count":36,
            "forecast_count":len(owners)+len(successor_forecasts)+len(third_forecasts),
            "score_count":30+len(successor_scores)+len(third_scores),
            "chain_checkpoint_bytes":chain_report["checkpoint_bytes"],
            "reserved_checkpoint_bytes":chain_report["reserved_checkpoint_bytes"],
            "chain_budget_bytes":chain_report["chain_budget_bytes"],
            "resident_ancestor_readers":0,"restart_preserved":True,
            "truncated_ancestry_rejected":True,"changed_budget_rejected":True,
            "generation_limit_rejected":True,"ancestor_withdrawal_blocked_tip":True,
            "descendant_files_preserved":True,"cross_protocol_target_count":0},sort_keys=True),flush=True)
        print("NETWORK_PROTOCOL_RENEWAL_JSON="+json.dumps({
            "renewal_plan_hash":renewal_plan["plan_hash"],
            "predecessor_protocol_hash":frozen["protocol_hash"],
            "successor_protocol_hash":successor_frozen["protocol_hash"],
            "predecessor_wave_count":16,"successor_wave_count":10,
            "successor_forecast_count":len(successor_forecasts),
            "successor_score_count":len(successor_scores),
            "successor_restart_preserved":True,"independent_initialization":True,
            "cross_protocol_target_count":0,"predecessor_withdrawal_blocked_renewal":True,
            "successor_files_preserved_on_predecessor_withdrawal":True},sort_keys=True),flush=True)
        print("NETWORK_WINDOW_SUPERVISOR_JSON="+json.dumps({
            "single_sample_per_refresh":True,"restart_during_overlap":True,
            "retired_restart_without_expansion":True,"budget_rejection_preserved_file":True,
            "coordinated_withdrawal_resumed":True,"window_count":2,
            "forecast_count":10,"score_count":30,
            "final_checkpoint_bytes":joint["checkpoint_bytes"],
            "checkpoint_budget_bytes":joint["checkpoint_budget_bytes"]},sort_keys=True),flush=True)
        print("NETWORK_WINDOW_ROLLOVER_JSON="+json.dumps({
            "protocol_hash":frozen["protocol_hash"],"window_plan_hashes":[p["plan_hash"] for p in plans],
            "report_hashes":[retired["result_hash"],new_report["result_hash"]],
            "wave_count":16,"forecast_count":len(owners),"score_count":30,
            "cross_window_targets":[list(item) for item in cross_window],
            "old_window_restart_during_drain":True,"old_window_resources_released":True,
            "withdrawal_tombstones":2},sort_keys=True),flush=True)
        call("shutdown",{})
        out,err=child.communicate(timeout=20)
        self.assertEqual(child.returncode,0,(out,err))
