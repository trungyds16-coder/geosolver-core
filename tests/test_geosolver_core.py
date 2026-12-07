# -*- coding: utf-8 -*-
"""
GeoSolver Core Test Suite - Zero GUI Dependencies
Tests pure provenance tracking and invariant classification directly on geosolver_core.
"""

from __future__ import annotations
from fractions import Fraction
import math
import unittest
import itertools
from geosolver_core.provenance import point_provenance_flag, snap_to_grid
from geosolver_core.classifier import classify_triangle, as_scaled_ints, as_exact_rationals


class TestGeoSolverCoreDirect(unittest.TestCase):
    def test_provenance_dag_and_taint_conservation(self):
        # 1. Clean parents produce exact derived point
        pA = {"id": "A", "source": "typed", "exact": True}
        pB = {"id": "B", "source": "typed", "exact": True}
        pM = {"id": "M", "source": "midpoint", "parents": [pA, pB]}
        self.assertTrue(point_provenance_flag(pM))

        # 2. Tainted parent taints derived point (Taint Conservation Law)
        pFree = {"id": "Free", "source": "free", "exact": False}
        pM_tainted = {"id": "M2", "source": "midpoint", "parents": [pA, pFree]}
        self.assertFalse(point_provenance_flag(pM_tainted))

        # 3. Cycle safety via _visiting set
        pC1 = {"id": "C1", "source": "midpoint", "parents": []}
        pC2 = {"id": "C2", "source": "midpoint", "parents": [pC1]}
        pC1["parents"] = [pC2]
        self.assertFalse(point_provenance_flag(pC1))

    def test_item_2_1_stale_flag_after_parent_drag(self):
        """Referee Item 2.1: Stored exact flag on derived point must not wash dynamic parent taint."""
        p1 = {"source": "typed", "exact": True}
        p2 = {"source": "typed", "exact": True}
        mid = {"source": "midpoint", "parents": [p1, p2], "exact": True}
        self.assertTrue(point_provenance_flag(mid))

        # Mutate parent to dragged
        p1["source"] = "dragged"
        p1["exact"] = False
        # Must evaluate to False under Taint Conservation Law
        self.assertFalse(point_provenance_flag(mid))

    def test_item_2_2_parent_order_independence_deep_dag(self):
        """Referee Item 2.2: Order independence across parent permutations on deep subtrees (depth 110)."""
        def make_chain(length: int, base: dict) -> dict:
            curr = base
            for _ in range(length):
                curr = {"source": "midpoint", "parents": [curr]}
            return curr

        leaf = {"source": "typed", "exact": True}
        N = make_chain(60, leaf)
        top = make_chain(50, N)

        root_top_N = {"source": "midpoint", "parents": [top, N]}
        root_N_top = {"source": "midpoint", "parents": [N, top]}

        flag_top_N = point_provenance_flag(root_top_N)
        flag_N_top = point_provenance_flag(root_N_top)

        self.assertTrue(flag_top_N)
        self.assertTrue(flag_N_top)
        self.assertEqual(flag_top_N, flag_N_top, "Provenance evaluation must be strictly order-invariant across parent list order")

    def test_provenance_deep_stack_iterative_safety(self):
        """Evaluates arbitrary depth (2,000 nodes) without RecursionError via iterative DFS."""
        def make_chain(length: int) -> dict:
            curr = {"source": "typed", "exact": True}
            for _ in range(length):
                curr = {"source": "midpoint", "parents": [curr]}
            return curr

        deep_chain = make_chain(2000)
        self.assertTrue(point_provenance_flag(deep_chain))

    def test_diamond_ladder_linear_complexity_depth_25(self):
        """Item 2 Audit: Verifies strict O(V+E) linear traversal on a 25-level diamond ladder.
        Without the `done` set and diamond memoization, shared ancestors trigger 2^25 re-expansions.
        With the `done` set, execution completes with strictly linear node evaluations (52 unique nodes).
        Uses a deterministic visit counter to eliminate CI timing flakiness.
        """
        import time

        class VisitCounterMemo(dict):
            """Tracks exact memoization set operations and lookups to verify linear O(V+E) complexity."""
            def __init__(self):
                super().__init__()
                self.eval_count = 0
                self.lookup_count = 0
            def __setitem__(self, k, v):
                self.eval_count += 1
                super().__setitem__(k, v)
            def __contains__(self, k):
                self.lookup_count += 1
                return super().__contains__(k)
            def get(self, k, default=None):
                self.lookup_count += 1
                return super().get(k, default)

        def build_diamond_ladder(n: int, taint_level: Optional[int] = None) -> dict:
            curr = [{"exact": True, "source": "typed"}]
            for level in range(n):
                if taint_level is not None and level == taint_level:
                    p1 = {"parents": list(curr), "source": "dragged", "exact": False}
                else:
                    p1 = {"parents": list(curr), "source": "midpoint"}
                p2 = {"parents": list(curr), "source": "midpoint"}
                curr = [p1, p2]
            return {"parents": curr, "source": "midpoint"}

        # Case A: Exact 25-level diamond ladder (V = 1 + 2*25 + 1 = 52 unique nodes)
        root_exact = build_diamond_ladder(25)
        memo_exact = VisitCounterMemo()
        t0 = time.perf_counter()
        flag_exact = point_provenance_flag(root_exact, memo=memo_exact)
        dt_exact = time.perf_counter() - t0

        self.assertTrue(flag_exact)
        # Deterministic node-visit counter: exactly 52 nodes evaluated across 25 diamond levels
        self.assertEqual(len(memo_exact), 52, "Each unique DAG node must be evaluated exactly once")
        self.assertEqual(memo_exact.eval_count, 52, "Total evaluation writes must equal unique node count (O(V))")
        self.assertLess(memo_exact.lookup_count, 500, "Lookups must be strictly linear in V + E")
        self.assertLess(dt_exact, 1.0, f"Diamond ladder depth 25 took {dt_exact:.4f}s; must be < 1.0s")

        # Case B: Taint injected at level 10 propagates to root
        root_tainted = build_diamond_ladder(25, taint_level=10)
        memo_tainted = VisitCounterMemo()
        flag_tainted = point_provenance_flag(root_tainted, memo=memo_tainted)
        self.assertFalse(flag_tainted)
        self.assertLessEqual(len(memo_tainted), 52)

        # Case C: Cycle injected into diamond ladder safely terminates with False
        curr = [{"exact": True, "source": "typed"}]
        cycle_node = {"source": "midpoint"}
        for level in range(25):
            if level == 12:
                p1 = cycle_node
                p2 = {"parents": [cycle_node], "source": "midpoint"}
                cycle_node["parents"] = [p2]
            else:
                p1 = {"parents": list(curr), "source": "midpoint"}
                p2 = {"parents": list(curr), "source": "midpoint"}
            curr = [p1, p2]
        root_cyclic = {"parents": curr, "source": "midpoint"}
        flag_cyclic = point_provenance_flag(root_cyclic)
        self.assertFalse(flag_cyclic)

    def test_decimal_lattice_exact_isosceles_regression(self):
        """Regression test: Decimal lattice coordinates where float squared lengths differ at 1e-16.
        A(0, 0), B(-2.0, -0.5), C(-1.6, -1.3) with scale factor 10 -> integer d2 = 425 for both AB and AC.
        Must evaluate to exact isosceles with apex at A.
        """
        pA = {"name": "A", "x": 0.0, "y": 0.0}
        pB = {"name": "B", "x": -2.0, "y": -0.5}
        pC = {"name": "C", "x": -1.6, "y": -1.3}
        res = classify_triangle(pA, pB, pC)
        self.assertTrue(res["is_triangle"])
        self.assertEqual(res["type"], "isosceles")
        self.assertEqual(res["vertex"], "A")
        self.assertTrue(res["exact"])

    def test_grid_snap_restores_exactness_and_returns_ints(self):
        """Tests snap_to_grid restores exactness and returns Python int types on integer coordinates."""
        sx, sy, src, exact = snap_to_grid(3.24, 4.76, grid_step=1.0)
        self.assertEqual((sx, sy), (3, 5))
        self.assertIsInstance(sx, int)
        self.assertIsInstance(sy, int)
        self.assertEqual(src, "grid_snap")
        self.assertTrue(exact)

    def test_shoelace_equilateral_unreachable_assertion(self):
        """Equilateral is unreachable on Z^2."""
        res = classify_triangle((0, 0), (1000, 0), (500, 866))
        self.assertEqual(res["type"], "isosceles")
        self.assertTrue(res["exact"])

    def test_permutation_invariance_all_six_orderings_headless(self):
        """Replicated in Headless CI Suite: All 6 permutations on discrete and continuous cases."""
        cases = [
            # 1. Right at B: A(0,0), B(4,0), C(4,3)
            {
                "points": [{"name": "A", "x": 0.0, "y": 0.0},
                           {"name": "B", "x": 4.0, "y": 0.0},
                           {"name": "C", "x": 4.0, "y": 3.0}],
                "expected_type": "right",
                "apex": "B"
            },
            # 2. Isosceles at B: A(-3,0), B(0,5), C(3,0)
            {
                "points": [{"name": "A", "x": -3.0, "y": 0.0},
                           {"name": "B", "x": 0.0, "y": 5.0},
                           {"name": "C", "x": 3.0, "y": 0.0}],
                "expected_type": "isosceles",
                "apex": "B"
            },
            # 3. Right-isosceles at C: A(0,4), B(4,0), C(0,0)
            {
                "points": [{"name": "A", "x": 0.0, "y": 4.0},
                           {"name": "B", "x": 4.0, "y": 0.0},
                           {"name": "C", "x": 0.0, "y": 0.0}],
                "expected_type": "right_isosceles",
                "apex": "C"
            }
        ]
        for case in cases:
            pts = case["points"]
            results = []
            for perm in itertools.permutations(pts):
                res = classify_triangle(perm[0], perm[1], perm[2])
                results.append((res["type"], res["vertex"]))
            first_t, first_v = results[0]
            self.assertEqual(first_t, case["expected_type"])
            self.assertEqual(first_v, case["apex"])
            for t, v in results[1:]:
                self.assertEqual(t, first_t)
                self.assertEqual(v, first_v)

    def test_near_tie_permutation_invariance_headless(self):
        """Replicated in Headless CI Suite: Adversarial near-tie case across all 6 permutations."""
        pA = {"name": "P", "x": 0.0, "y": 0.0, "source": "dragged", "exact": False}
        pB = {"name": "Q", "x": 1.0, "y": 0.0, "source": "dragged", "exact": False}
        pC = {"name": "R", "x": 0.51, "y": 0.86598, "source": "dragged", "exact": False}

        results = []
        for perm in itertools.permutations([pA, pB, pC]):
            res = classify_triangle(perm[0], perm[1], perm[2], points_exact=False)
            results.append((res["type"], res["vertex"]))

        first_t, first_v = results[0]
        self.assertEqual(first_t, "isosceles")
        self.assertEqual(first_v, "P")
        for t, v in results[1:]:
            self.assertEqual(t, first_t)
            self.assertEqual(v, first_v)

    def test_reviewer2_six_decimal_not_rounded_to_exact(self):
        """Reviewer 2 Issue 2(a): (0,0), (2,0), (1.000009, 5) must NOT be rounded to exact isosceles."""
        r_untagged = classify_triangle((0, 0), (2, 0), (1.000009, 5))
        self.assertFalse(r_untagged["exact"])

        r_explicit = classify_triangle((0, 0), (2, 0), (1.000009, 5), points_exact=True)
        self.assertEqual(r_explicit["type"], "scalene")
        self.assertTrue(r_explicit["exact"])

        r_frac = classify_triangle((0, 0), (2, 0), (Fraction("1.000009"), 5))
        self.assertEqual(r_frac["type"], "scalene")
        self.assertTrue(r_frac["exact"])

    def test_reviewer2_micro_triangle_not_coincident(self):
        """Reviewer 2 Issue 2(b): (0,0), (0.000005, 0), (0, 0.000005) is a valid right-isosceles triangle."""
        r_untagged = classify_triangle((0, 0), (0.000005, 0), (0, 0.000005))
        self.assertTrue(r_untagged["is_triangle"])
        self.assertEqual(r_untagged["type"], "right_isosceles")
        self.assertEqual(r_untagged["vertex"], "A")
        self.assertFalse(r_untagged["exact"])

        r_frac = classify_triangle((0, 0), (Fraction(5, 1000000), 0), (0, Fraction(5, 1000000)))
        self.assertTrue(r_frac["is_triangle"])
        self.assertEqual(r_frac["type"], "right_isosceles")
        self.assertEqual(r_frac["vertex"], "A")
        self.assertTrue(r_frac["exact"])

    def test_exact_arbitrary_rationals(self):
        """Non-terminating rationals like 1/3 are exact over Q^2 via Fraction inputs."""
        r = classify_triangle((Fraction(0), Fraction(0)), (Fraction(1, 3), Fraction(0)), (Fraction(0), Fraction(1, 3)))
        self.assertTrue(r["is_triangle"])
        self.assertEqual(r["type"], "right_isosceles")
        self.assertEqual(r["vertex"], "A")
        self.assertTrue(r["exact"])

    def test_irrational_compass_equilateral_is_continuous(self):
        """Irrational coordinates like sqrt(3)/2 fall into continuous mode with exact=False."""
        r = classify_triangle((0, 0), (1, 0), (0.5, math.sqrt(3) / 2))
        self.assertTrue(r["is_triangle"])
        self.assertEqual(r["type"], "equilateral")
        self.assertFalse(r["exact"])


if __name__ == "__main__":
    unittest.main()
