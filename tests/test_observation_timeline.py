"""Actual coverage-aware wave analysis and immutable receipt replay controls."""
from contextlib import redirect_stdout
from copy import deepcopy
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from sociolab import observation_timeline as ot
from sociolab import observation_protocol as op
from sociolab.cli import main
from sociolab.semantic_llm import _digest
from test_observation_protocol import fixture,protocol,at,ACTORS,relation_rows,set_relation


class ObservationTimelineTests(unittest.TestCase):
    def test_preflight_preserved_and_actual_complete_network_analysis(self):
        f,packets=fixture()
        before=deepcopy((f,packets))
        result=ot.observation_timeline(f,packets,as_of=at(29))
        self.assertEqual((f,packets),before)
        self.assertEqual(result["preflight"],op.preflight_observations(f,packets,as_of=at(29)))
        self.assertEqual(result["analysis_status"],"OK")
        self.assertEqual(len(result["waves"]),4)
        self.assertEqual(len(result["adjacent_changes"]),3)
        first,second=result["waves"][:2]
        a,b=(w["network_structure"] for w in (first,second))
        self.assertEqual(a["directed_edge_count"],4)
        self.assertAlmostEqual(a["directed_density"],1/3)
        self.assertEqual(a["weak_component_count"],1)
        self.assertEqual(a["strong_component_count"],1)
        self.assertEqual(a["centrality_status"],"OK")
        self.assertIsNone(a["centrality_reason"])
        self.assertEqual(a["centrality_work_units"],32)
        self.assertEqual(a["positive_betweenness_actor_count"],4)
        self.assertEqual(b["weak_component_count"],2)
        self.assertEqual(b["strong_component_count"],2)
        self.assertEqual(b["positive_betweenness_actor_count"],0)
        self.assertEqual(b["positive_maximum_betweenness_actor_count"],0)
        change=result["adjacent_changes"][0]
        self.assertEqual(change["relation"]["known_overlap"],12)
        self.assertEqual(change["relation"]["observed_additions"],4)
        self.assertEqual(change["relation"]["observed_removals"],4)
        self.assertEqual(change["structure"]["positive_maximum_betweenness_set_left_count"],4)
        self.assertEqual(change["behavior"]["known_overlap"],4)
        self.assertEqual(change["behavior"]["increased"],3)
        self.assertEqual(change["behavior"]["decreased"],1)
        joint=change["joint_degree_behavior"]
        self.assertEqual(joint["status"],"COMPARABLE")
        for direction in ("incoming","outgoing"):
            self.assertEqual(joint[direction]["comparable_actors"],4)
            self.assertEqual(joint[direction]["counts"]["increased"]["same"],3)
            self.assertEqual(joint[direction]["counts"]["decreased"]["same"],1)
            self.assertEqual(joint[direction]["turnover_counts"]["increased"]["mixed_balanced"],3)
            self.assertEqual(joint[direction]["turnover_counts"]["decreased"]["mixed_balanced"],1)
            self.assertEqual(joint[direction]["turnover_counts"]["increased"]["unchanged"],0)
            self.assertEqual(joint[direction]["partner_change_counts"]["increased"],
                {"additions":3,"removals":3})
        self.assertEqual(result,ot.observation_timeline(f,list(reversed(packets)),as_of=at(29)))
        for actor in ACTORS:
            self.assertNotIn(actor,json.dumps(result))
        for flag in ("observations_admitted","authorization_verified","actor_tokens_exported",
            "individual_measurements_exported","graph_mutated","model_fitted","forecast_validated",
            "causal_effect_identified","public_release_safe"):
            self.assertFalse(result[flag])
        self.assertEqual(result["result_hash"],_digest({k:v for k,v in result.items() if k!="result_hash"}))

    def test_coverage_change_is_not_addition_or_removal(self):
        f,p=fixture()
        # One observed positive is no longer known; one observed zero
        # becomes unknown; next wave both become observed again.
        set_relation(p[2],0,1,None)
        set_relation(p[2],0,3,None)
        with patch("sociolab.observation_timeline.community_report",
                   wraps=ot.community_report) as graph_calls:
            r=ot.observation_timeline(f,p,as_of=at(29))
        self.assertEqual(graph_calls.call_count,3)
        self.assertEqual(r["waves"][1]["network_structure"]["reason"],"incomplete_relation_coverage")
        first,second=(row["relation"] for row in r["adjacent_changes"][:2])
        self.assertEqual(first["coverage_lost"],2)
        self.assertEqual(first["transition_counts"]["present"]["unknown"],1)
        self.assertEqual(first["transition_counts"]["absent"]["unknown"],1)
        self.assertEqual(first["observed_removals"],3)
        self.assertEqual(second["coverage_gained"],2)
        self.assertEqual(second["transition_counts"]["unknown"]["present"],1)
        self.assertEqual(second["observed_additions"],3)
        self.assertTrue(all(row["structure"]["status"]=="NOT_RUN" for row in r["adjacent_changes"][:2]))
        for pair in r["adjacent_changes"][:2]:
            joint=pair["joint_degree_behavior"]
            self.assertEqual(joint["outgoing"]["comparable_actors"],3)
            self.assertEqual(joint["outgoing"]["relation_coverage_missing_only"],1)
            self.assertEqual(joint["incoming"]["comparable_actors"],2)
            self.assertEqual(joint["incoming"]["relation_coverage_missing_only"],2)
            for direction in ("incoming","outgoing"):
                self.assertEqual(sum(sum(row.values()) for row in joint[direction]["counts"].values()),
                    joint[direction]["comparable_actors"])

    def test_joint_degree_behavior_direction_and_coverage_partitions(self):
        f,p=fixture()
        p[0]["measurements"]=relation_rows({(0,1),(0,2),(1,0),(2,3)})
        p[2]["measurements"]=relation_rows({(0,1),(1,2),(2,0),(2,3),(3,0)})
        p[3]["measurements"]=[2,2,3,4]
        r=ot.observation_timeline(f,p,as_of=at(29))
        joint=r["adjacent_changes"][0]["joint_degree_behavior"]
        self.assertEqual(joint["outgoing"]["counts"],{
            "decreased":{"decreased":0,"same":0,"increased":2},
            "same":{"decreased":0,"same":1,"increased":0},
            "increased":{"decreased":1,"same":0,"increased":0}})
        self.assertEqual(joint["incoming"]["counts"],{
            "decreased":{"decreased":0,"same":2,"increased":0},
            "same":{"decreased":0,"same":1,"increased":0},
            "increased":{"decreased":0,"same":0,"increased":1}})
        # The same joint denominator distinguishes equal degree with changed
        # partners (actor 1 outgoing / actor 2 incoming) from unchanged sets.
        states=("unchanged","additions_only","removals_only","mixed_balanced",
            "mixed_net_increase","mixed_net_decrease")
        def expected(**cells):
            return {state:cells.get(state,0) for state in states}
        self.assertEqual(joint["outgoing"]["turnover_counts"],{
            "decreased":expected(additions_only=2),
            "same":expected(mixed_balanced=1),
            "increased":expected(removals_only=1)})
        self.assertEqual(joint["incoming"]["turnover_counts"],{
            "decreased":expected(unchanged=1,mixed_balanced=1),
            "same":expected(unchanged=1),
            "increased":expected(mixed_net_increase=1)})
        self.assertEqual(joint["outgoing"]["partner_change_counts"],{
            "decreased":{"additions":2,"removals":0},
            "same":{"additions":1,"removals":1},
            "increased":{"additions":0,"removals":1}})
        self.assertEqual(joint["incoming"]["partner_change_counts"],{
            "decreased":{"additions":1,"removals":1},
            "same":{"additions":0,"removals":0},
            "increased":{"additions":2,"removals":1}})
        reversed_packets=deepcopy(p)
        for i,j in ((0,2),(1,3)):
            reversed_packets[i]["measurements"],reversed_packets[j]["measurements"]=(
                reversed_packets[j]["measurements"],reversed_packets[i]["measurements"])
        reverse=ot.observation_timeline(f,reversed_packets,as_of=at(29))["adjacent_changes"][0]["joint_degree_behavior"]
        self.assertEqual(reverse["incoming"]["turnover_counts"]["decreased"],expected(mixed_net_decrease=1))
        self.assertEqual(reverse["incoming"]["partner_change_counts"]["decreased"],{"additions":1,"removals":2})
        # Lose one incident dyad and an independent behavior measurement.
        # Source 0 and target 1 affect distinct directional denominators.
        set_relation(p[2],0,1,None)
        p[3]["measurements"][1]=None
        r=ot.observation_timeline(f,p,as_of=at(29))
        joint=r["adjacent_changes"][0]["joint_degree_behavior"]
        self.assertEqual([joint["outgoing"][key] for key in ("comparable_actors",
            "relation_coverage_missing_only","behavior_coverage_missing_only","both_coverage_missing")],[2,1,1,0])
        self.assertEqual([joint["incoming"][key] for key in ("comparable_actors",
            "relation_coverage_missing_only","behavior_coverage_missing_only","both_coverage_missing")],[3,0,0,1])
        self.assertEqual(joint["outgoing"]["counts"]["decreased"]["increased"],2)
        self.assertEqual(joint["incoming"]["counts"]["increased"]["increased"],1)
        self.assertEqual(joint["incoming"]["counts"]["decreased"]["same"],2)
        self.assertEqual(joint["outgoing"]["turnover_counts"]["decreased"],expected(additions_only=2))
        self.assertEqual(joint["outgoing"]["partner_change_counts"]["decreased"],{"additions":2,"removals":0})
        self.assertEqual(joint["outgoing"]["turnover_counts"]["increased"],expected())
        self.assertEqual(joint["incoming"]["turnover_counts"]["decreased"],expected(unchanged=1,mixed_balanced=1))
        self.assertEqual(joint["incoming"]["turnover_counts"]["increased"],expected(mixed_net_increase=1))
        self.assertEqual(joint["incoming"]["turnover_counts"]["same"],expected())
        for actor in ACTORS:
            self.assertNotIn(actor,json.dumps(joint))

    def test_missing_relation_is_unknown_not_empty_graph_and_no_gap_bridge(self):
        f,p=fixture()
        del p[2]
        r=ot.observation_timeline(f,p,as_of=at(29))
        self.assertEqual(r["waves"][1]["relation_coverage"]["status"],"MISSING")
        self.assertEqual(r["waves"][1]["network_structure"]["status"],"NOT_RUN")
        first,second=r["adjacent_changes"][:2]
        self.assertEqual(first["relation"]["status"],"NO_KNOWN_OVERLAP")
        self.assertEqual(first["relation"]["coverage_lost"],12)
        self.assertEqual(first["relation"]["observed_removals"],0)
        self.assertEqual(second["relation"]["coverage_gained"],12)
        self.assertEqual(second["relation"]["observed_additions"],0)
        self.assertEqual(first["structure"]["status"],"NOT_RUN")
        self.assertEqual(second["structure"]["status"],"NOT_RUN")
        for pair in (first,second):
            community=pair["joint_community_behavior"]
            self.assertEqual(community["status"],"NOT_RUN")
            self.assertEqual(community["community_unavailable_only"],4)
            self.assertIsNone(community["lineage_counts"])
            self.assertIsNone(community["alignment_counts"])
            joint=pair["joint_degree_behavior"]
            self.assertEqual(joint["status"],"NO_KNOWN_OVERLAP")
            for direction in ("incoming","outgoing"):
                self.assertEqual(joint[direction]["relation_coverage_missing_only"],4)
                self.assertEqual(sum(sum(row.values()) for row in joint[direction]["turnover_counts"].values()),0)
                self.assertEqual(sum(sum(row.values()) for row in joint[direction]["partner_change_counts"].values()),0)
        self.assertEqual(r["adjacent_changes"][2]["structure"]["status"],"OK")

    def test_complete_relation_independent_of_missing_behavior(self):
        f,p=fixture()
        del p[3]
        r=ot.observation_timeline(f,p,as_of=at(29))
        self.assertEqual(r["preflight"]["structural_status"],"NOT_READY")
        self.assertEqual(r["waves"][1]["network_structure"]["status"],"OK")
        self.assertEqual(r["waves"][1]["behavior"]["status"],"NO_KNOWN_BEHAVIOR")
        c=r["adjacent_changes"][0]
        self.assertEqual(c["structure"]["status"],"OK")
        self.assertEqual(c["behavior"]["coverage_lost"],4)
        self.assertEqual(c["behavior"]["status"],"NO_KNOWN_OVERLAP")
        self.assertEqual(r["adjacent_changes"][1]["behavior"]["coverage_gained"],4)
        for pair in r["adjacent_changes"][:2]:
            joint=pair["joint_degree_behavior"]
            self.assertEqual(joint["status"],"NO_KNOWN_OVERLAP")
            for direction in ("incoming","outgoing"):
                self.assertEqual(joint[direction]["behavior_coverage_missing_only"],4)

    def test_actual_community_merge_and_split_are_aggregated(self):
        f,p=fixture()
        mutual={(0,1),(1,0),(2,3),(3,2)}
        p[0]["measurements"]=relation_rows(mutual)
        p[2]["measurements"]=relation_rows({(i,j) for i in range(4) for j in range(4) if i!=j})
        p[4]["measurements"]=relation_rows(mutual)
        r=ot.observation_timeline(f,p,as_of=at(29))
        self.assertEqual(r["waves"][0]["network_structure"]["community_sizes"],[2,2])
        self.assertEqual(r["waves"][1]["network_structure"]["community_sizes"],[4])
        a,b=(x["structure"] for x in r["adjacent_changes"][:2])
        self.assertFalse(a["same_partition"])
        self.assertEqual(a["merge_destination_community_count"],1)
        self.assertEqual(a["split_source_community_count"],0)
        self.assertEqual(b["split_source_community_count"],1)
        self.assertEqual(b["merge_destination_community_count"],0)
        self.assertEqual(a["matched_member_fraction"],.5)
        self.assertNotIn("members",a)
        merge,split=(x["joint_community_behavior"] for x in r["adjacent_changes"][:2])
        for report,event,increases,decreases in ((merge,"merge_only",3,1),(split,"split_only",1,3)):
            self.assertEqual(report["status"],"COMPARABLE")
            self.assertEqual(report["comparable_actors"],4)
            self.assertEqual(report["lineage_counts"]["increased"][event],increases)
            self.assertEqual(report["lineage_counts"]["decreased"][event],decreases)
            self.assertEqual(report["alignment_counts"]["increased"]["tied_largest_overlap"],increases)
            self.assertEqual(report["alignment_counts"]["decreased"]["tied_largest_overlap"],decreases)
        # Complete partitions remain usable when the behavior source is missing.
        p[3]["measurements"]=[None]*4
        r=ot.observation_timeline(f,p,as_of=at(29))
        for pair in r["adjacent_changes"][:2]:
            self.assertEqual(pair["structure"]["status"],"OK")
            self.assertEqual(pair["joint_community_behavior"]["status"],"NO_KNOWN_OVERLAP")
            self.assertEqual(pair["joint_community_behavior"]["behavior_missing_only"],4)

    def test_community_alignment_is_label_invariant_and_does_not_force_migration(self):
        actors=[f"p-{i:016x}" for i in range(1,7)]
        before=[actors[:3],actors[3:]]
        after=[actors[:2],actors[2:]]
        structure,membership=ot._community_changes(actors,before,after,None,None)
        self.assertEqual(structure["split_source_community_count"],1)
        self.assertEqual(structure["merge_destination_community_count"],1)
        self.assertEqual(membership,(
            ("split_only","reciprocal_anchor"),("split_only","reciprocal_anchor"),
            ("split_and_merge","between_distinct_anchors"),
            ("merge_only","reciprocal_anchor"),("merge_only","reciprocal_anchor"),
            ("merge_only","reciprocal_anchor")))
        self.assertEqual((structure,membership),ot._community_changes(actors,
            [list(reversed(g)) for g in reversed(before)],list(reversed(after)),None,None))
        joint=ot._joint_community_behavior(membership,[1,2,3,4,5,None],[2,2,2,5,4,3])
        self.assertEqual(joint["comparable_actors"],5)
        self.assertEqual(joint["behavior_missing_only"],1)
        self.assertEqual(joint["lineage_counts"]["decreased"]["split_and_merge"],1)
        self.assertEqual(joint["alignment_counts"]["decreased"]["between_distinct_anchors"],1)
        self.assertEqual(joint["alignment_counts"]["increased"]["reciprocal_anchor"],2)
        self.assertEqual(joint["alignment_counts"]["same"]["reciprocal_anchor"],1)
        for field in ("lineage_counts","alignment_counts"):
            self.assertEqual(sum(sum(row.values()) for row in joint[field].values()),5)
        _,unchanged=ot._community_changes(actors,before,list(reversed(before)),None,None)
        self.assertEqual(unchanged,(("same_member_set","same_member_set"),)*6)
        # An unequal split without an independent reciprocal destination is
        # not a migration candidate; its small branch remains unresolved.
        _,split=ot._community_changes(actors,before,[actors[:2],actors[2:3],actors[3:]],None,None)
        self.assertEqual(split[2],("split_only","unresolved_correspondence"))
        for actor in actors:
            self.assertNotIn(actor,json.dumps(joint))

    def test_ordinal_change_direction_only_on_observed_pairs(self):
        f,p=fixture()
        p[1]["measurements"]=[1,None,4,5]
        p[3]["measurements"]=[2,3,None,4]
        r=ot.observation_timeline(f,p,as_of=at(29))
        c=r["adjacent_changes"][0]["behavior"]
        self.assertEqual((c["known_overlap"],c["increased"],c["decreased"],c["same"]),(2,1,1,0))
        self.assertEqual((c["coverage_gained"],c["coverage_lost"],c["unknown_both"]),(1,1,0))
        self.assertEqual(r["waves"][0]["behavior"]["observed_level_counts"],{"1":1,"4":1,"5":1})

    def test_known_edgeless_graph_and_budget_are_not_missing_coverage(self):
        f,p=fixture()
        p[0]["measurements"]=relation_rows(set())
        r=ot.observation_timeline(f,p,as_of=at(29))
        a=r["waves"][0]["network_structure"]
        self.assertEqual(a["status"],"OK")
        self.assertEqual(a["community_status"],"NO_EDGES")
        self.assertEqual(a["community_count"],4)
        self.assertEqual(a["isolate_count"],4)
        self.assertEqual(a["maximum_unweighted_betweenness"],0)
        self.assertIsNone(a["modularity"])
        with patch.object(ot,"MAX_COMMUNITY_EDGES",2):
            r=ot.observation_timeline(f,p,as_of=at(29))
        self.assertEqual(r["waves"][0]["network_structure"]["status"],"OK")
        self.assertEqual(r["waves"][1]["network_structure"]["reason"],"structure_edge_budget_exceeded")
        self.assertEqual(r["waves"][1]["network_structure"]["directed_edge_count"],4)
        with patch.object(ot,"MAX_COMMUNITY_NODES",3), \
                patch("sociolab.observation_timeline.community_report",
                    side_effect=AssertionError("node budget must precede graph analysis")):
            r=ot.observation_timeline(f,p,as_of=at(29))
        self.assertTrue(all(w["network_structure"]["reason"]=="structure_node_budget_exceeded"
            for w in r["waves"]))
        self.assertEqual(r["adjacent_changes"][0]["relation"]["known_overlap"],12)
        # Community analysis and endpoint accounting remain available even
        # when exact centrality cannot be admitted. No estimated top set.
        with patch.object(ot,"MAX_CENTRALITY_WORK",0), \
                patch("sociolab.observation_timeline.nx.betweenness_centrality",
                    side_effect=AssertionError("exact centrality exceeds work budget")):
            r=ot.observation_timeline(f,p,as_of=at(29))
        for wave in r["waves"]:
            structure=wave["network_structure"]
            self.assertEqual(structure["status"],"OK")
            self.assertEqual(sum(structure["community_sizes"]),4)
            self.assertEqual(structure["centrality_status"],"NOT_RUN")
            self.assertEqual(structure["centrality_reason"],"exact_betweenness_work_budget_exceeded")
            self.assertIsNone(structure["maximum_unweighted_betweenness"])
        for change in r["adjacent_changes"]:
            structure=change["structure"]
            self.assertEqual(structure["status"],"OK")
            self.assertEqual(structure["centrality_status"],"NOT_RUN")
            self.assertIsNone(structure["positive_maximum_betweenness_set_same"])
            self.assertIsNone(structure["positive_maximum_betweenness_set_overlap_count"])

    def test_roster_conflict_withdrawal_and_external_scope(self):
        f,p=fixture()
        p[1]["actor_status"][0]="ABSENT"
        p[1]["measurements"][0]=None
        r=ot.observation_timeline(f,p,as_of=at(29))
        self.assertEqual(r["waves"][0]["network_structure"]["reason"],"actor_status_disagreement")
        joint=r["adjacent_changes"][0]["joint_degree_behavior"]
        self.assertEqual(joint["reason"],"actor_status_disagreement")
        self.assertIsNone(joint["incoming"])
        self.assertIsNone(joint["outgoing"])
        p[-1]["actor_status"][0]="WITHDRAWN"
        p[-1]["measurements"][0]=None
        with patch("sociolab.observation_timeline.community_report",side_effect=AssertionError("withheld")):
            r=ot.observation_timeline(f,p,as_of=at(29))
        self.assertEqual(r["analysis_reason"],"withdrawal_requires_governance_review")
        self.assertEqual(r["waves"],[])
        self.assertEqual(r["adjacent_changes"],[])
        spec=protocol()
        spec.update(origin="external_observation",source_reference="https://example.invalid/study")
        spec["authorization"]["status"]="RESEARCH_USE_DECLARED"
        f,p=fixture(spec)
        r=ot.observation_timeline(f,p,as_of=at(29))
        self.assertEqual(r["preflight"]["structural_status"],"READY_FOR_SEPARATE_REVIEW")
        self.assertEqual(r["analysis_reason"],"external_observation_requires_separate_admission")
        self.assertEqual(r["waves"],[])

    def test_advance_pending_closed_missing_and_late_receipts(self):
        f,p=fixture()
        first=ot.observation_timeline(f,[],as_of=at())
        self.assertEqual(first["analysis_status"],"PENDING")
        a=ot.advance_observation_timeline(f,p[:1],first,as_of=at(7,1))
        self.assertEqual(a["new_packet_count"],1)
        self.assertEqual(a["newly_closed_wave_count"],0)
        self.assertEqual(a["next"]["waves"],[])
        b=ot.advance_observation_timeline(f,p[:1],a["next"],as_of=at(8))
        self.assertEqual(b["new_packet_count"],0)
        self.assertEqual(b["newly_closed_wave_count"],1)
        self.assertEqual(b["next"]["waves"][0]["network_structure"]["status"],"OK")
        self.assertEqual(b["next"]["waves"][0]["behavior_coverage"]["status"],"MISSING")
        p[1]["received_at"]=at(9)
        c=ot.advance_observation_timeline(f,p[:2],b["next"],as_of=at(10))
        self.assertEqual(c["new_late_packet_count"],1)
        self.assertEqual(c["newly_closed_wave_count"],0)
        self.assertEqual(c["next"]["waves"][0]["behavior_coverage"]["status"],"LATE")
        self.assertEqual(c["next"]["waves"][0]["behavior"]["known_actor_count"],0)
        self.assertEqual(c["previous_result_hash"],b["next"]["result_hash"])
        self.assertTrue(c["historical_receipt_prefix_replayed"])
        self.assertFalse(c["external_timestamp_authenticated"])

    def test_advance_refuses_backdated_insertions_deletion_and_edits(self):
        f,p=fixture()
        first=ot.observation_timeline(f,p[:1],as_of=at(8))
        with self.assertRaisesRegex(ValueError,"does not replay"):
            ot.advance_observation_timeline(f,p[:2],first,as_of=at(10))
        with self.assertRaisesRegex(ValueError,"does not replay"):
            ot.advance_observation_timeline(f,[],first,as_of=at(10))
        edited=deepcopy(p[:1])
        set_relation(edited[0],0,1,0)
        with self.assertRaisesRegex(ValueError,"does not replay"):
            ot.advance_observation_timeline(f,edited,first,as_of=at(10))
        forged=deepcopy(first)
        forged["waves"][0]["network_structure"]["directed_edge_count"]=99
        forged["result_hash"]=_digest({k:v for k,v in forged.items() if k!="result_hash"})
        with self.assertRaisesRegex(ValueError,"does not replay"):
            ot.advance_observation_timeline(f,p[:1],forged,as_of=at(10))
        with self.assertRaisesRegex(ValueError,"strictly later"):
            ot.advance_observation_timeline(f,p[:1],first,as_of=at(8))

    def test_future_withdrawal_withholds_current_not_retroactive_erasure(self):
        f,p=fixture()
        first=ot.observation_timeline(f,p[:2],as_of=at(8))
        p[3]["actor_status"][0]="WITHDRAWN"
        p[3]["measurements"][0]=None
        r=ot.advance_observation_timeline(f,p[:4],first,as_of=at(15))
        self.assertEqual(r["next"]["analysis_status"],"WITHHELD")
        self.assertEqual(r["next"]["waves"],[])
        self.assertFalse(r["retained_previous_report_erased"])
        self.assertEqual(r["previous_result_hash"],first["result_hash"])

    def test_actual_timeline_and_advance_cli(self):
        f,p=fixture()
        with TemporaryDirectory() as temp:
            root=Path(temp)
            frozen,packets,previous=(root/x for x in ("frozen.json","packets.json","previous.json"))
            frozen.write_text(json.dumps(f),encoding="utf-8")
            packets.write_text(json.dumps(p[:2]),encoding="utf-8")
            out=io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(main(["observation","timeline",str(frozen),str(packets),"--as-of",at(8)]),0)
            first=json.loads(out.getvalue())
            self.assertEqual(first,ot.observation_timeline(f,p[:2],as_of=at(8)))
            previous.write_text(json.dumps(first),encoding="utf-8")
            packets.write_text(json.dumps(p[:4]),encoding="utf-8")
            out=io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(main(["observation","advance",str(frozen),str(packets),str(previous),
                    "--as-of",at(15)]),0)
            self.assertEqual(json.loads(out.getvalue()),ot.advance_observation_timeline(f,p[:4],first,as_of=at(15)))
