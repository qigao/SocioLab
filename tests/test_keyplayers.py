from pathlib import Path
import io
import json
import sys
import unittest
from contextlib import redirect_stdout
from itertools import permutations
from math import fsum
from unittest.mock import patch

import networkx as nx

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from sociolab.cli import main
from sociolab.keyplayers import karate_keyplayers_report, score_key_group
from sociolab.references import karate_club_report


def _enumerated_group_score(graph, members):
    group = set(members)
    outside = set(graph) - group
    fractions = []
    for source, target in permutations(outside, 2):
        try:
            paths = list(nx.all_shortest_paths(graph, source, target))
        except nx.NetworkXNoPath:
            continue
        fractions.append(sum(bool(group.intersection(path[1:-1])) for path in paths) / len(paths))
    return fsum(fractions) / (len(outside) * (len(outside) - 1))


class UpstreamKeyPlayerTest(unittest.TestCase):
    def test_group_scores_match_independent_paths_with_ties_and_disconnection(self):
        # Two equally short routes: one passes through both group members,
        # the other through neither. Count the first route exactly once.
        directed = nx.DiGraph([("s","a"),("a","b"),("b","t"),
                               ("s","x"),("x","y"),("y","t")])
        directed.add_node("isolated")
        for graph in (directed, directed.to_undirected()):
            for group in (["a","b"],["b","a"],["x","a"],["isolated","b"]):
                with self.subTest(directed=graph.is_directed(), group=group):
                    score = score_key_group(graph,group)
                    self.assertAlmostEqual(score["score"], _enumerated_group_score(graph,group))
                    self.assertEqual(score["algorithm"],"sociolab.shortest_path_group_betweenness")
        # Two triangles connected by a bridge, including a non-central pair
        # whose upstream matrix update exhibited iteration-order dependence.
        bridge = nx.Graph([("A","B"),("A","C"),("B","C"),("C","D"),
                           ("D","E"),("D","F"),("E","F")])
        for group in (["C","D"],["A","D"],["B","D"],["A","B"]):
            self.assertAlmostEqual(score_key_group(bridge,group)["score"],
                _enumerated_group_score(bridge,group))
        self.assertAlmostEqual(score_key_group(bridge,["C","D"])["score"],2/3)

    def test_real_upstream_group_selection(self):
        with patch('networkx.prominent_group', wraps=nx.prominent_group) as original:
            report = karate_keyplayers_report(2)
            original.assert_called_once()
        self.assertEqual(report['engine'], 'networkx')
        self.assertEqual(report['kind'], 'REFERENCE_MODEL_RESULT')
        self.assertFalse(report['directed'])
        self.assertEqual(report['relation'], 'undirected_observed_social_interaction')
        selected = [int(actor) for actor in report['selected_actor_ids']]
        self.assertEqual(len(selected), 2)
        self.assertEqual(len(set(selected)), 2)
        self.assertTrue(all(actor in nx.karate_club_graph() for actor in selected))
        # Enumerating paths is appropriate only for this small independent
        # test oracle, not for production scoring.
        independently_measured = _enumerated_group_score(nx.karate_club_graph(), selected)
        self.assertAlmostEqual(report['group_betweenness'], independently_measured)
        self.assertEqual(report['score_algorithm'], 'sociolab.shortest_path_group_betweenness')
        self.assertLess(abs(report['upstream_selection_score'] - independently_measured), 0.011)
        self.assertGreaterEqual(independently_measured, 0)
        self.assertLessEqual(independently_measured, 1)
        self.assertFalse(report['global_optimum_claim'])
        self.assertEqual(report['source_record_hash'], karate_club_report()['source_record_hash'])

    def test_singleton_group_is_same_as_upstream_node_betweenness(self):
        report = karate_keyplayers_report(1)
        actor = int(report['selected_actor_ids'][0])
        self.assertAlmostEqual(
            report['group_betweenness'],
            nx.betweenness_centrality(nx.karate_club_graph())[actor],
        )

    def test_reject_invalid_group_sizes_before_invoking_upstream(self):
        for size in (0, 5, -1, True, 1.0, None):
            with self.subTest(size=size):
                with self.assertRaises(ValueError):
                    karate_keyplayers_report(size)

    def test_cli_calls_upstream_and_prints_typed_report(self):
        output = io.StringIO()
        with redirect_stdout(output):
            self.assertEqual(main(['keyplayers', '--size', '1']), 0)
        report = json.loads(output.getvalue())
        self.assertEqual(report['selected_actor_ids'], ['0'])
        self.assertEqual(report['group_size'], 1)
        self.assertFalse(report['global_optimum_claim'])


if __name__ == '__main__':
    unittest.main()
