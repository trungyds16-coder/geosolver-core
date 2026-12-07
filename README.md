# GeoSolver 2D Core (`geosolver-core`)

A dependency-free Python 3.10+ micro-kernel for **exactness-aware, vertex-permutation-invariant 2D triangle classification** in interactive geometry tools and automated grading scripts.

- **License:** GNU General Public License v3.0 or later (GPLv3)
- **Zenodo Archive (v3.2.1):** `10.5281/zenodo.24249595`
- **Repository:** `https://github.com/trungyds16-coder/geosolver-core`

---

## Key Features

1. **Dual-Regime Exact & Tolerance Evaluation:**
   - **Exact Rational Mode (`exact=True`):** Evaluates squared side lengths and dot products over exact integer or `fractions.Fraction` coordinates in $\mathbb{Q}^2$ (with zero floating-point rounding drift).
   - **Continuous Tolerance Mode (`exact=False`):** Evaluates freehand/dragged or irrational coordinates (such as $\sqrt{3}/2$ in compass constructions) using scale-normalized relative edge tolerance (`tol_rel=0.006`) and cosine orthogonality tolerance (`cos_tol=0.015`).
2. **Vertex-Permutation Invariance & Apex Equivariance:**
   - Candidate hypotheses are ordered strictly along the specificity hierarchy `equilateral > right_isosceles > {isosceles, right} > scalene` and ranked by the label-free key `(\Delta(v), d_{\text{opp}}^2(v))`, where $\Delta(v) = |a - b| / \max(a, b)$, ensuring identical type verdicts and equivariant apex selection across all $3! = 6$ vertex orderings.
3. **Construction-Graph Provenance Tracking (`provenance.py`):**
   - Iterative topological post-order DFS with cycle detection and memoization ($O(V + E)$ linear complexity) propagates non-exact ("freehand") provenance flags from parent points to derived constructions (midpoints, intersections, projections).

---

## Installation

Install directly from a local clone with zero third-party dependencies:

```bash
pip install .
```

For editable development installation:

```bash
pip install -e .
```

---

## Quickstart & API Reference

### Function Signature

```python
from geosolver_core import classify_triangle

result = classify_triangle(
    pA,
    pB,
    pC,
    points_exact=None,  # Optional[bool]: force exact (True) or tolerance (False) mode
    tol_rel=0.006,      # Relative edge-length tolerance in continuous mode
    cos_tol=0.015,      # |cos(theta)| threshold for right angles in continuous mode (~0.86 deg)
)
```

Each vertex `pA`, `pB`, `pC` may be either:
- A tuple/list `(x, y)` of numbers (`int`, `float`, `Decimal`, or `Fraction`), or
- A dictionary `{"x": x, "y": y, "name": "A", "source": ..., "exact": ..., "parents": [...]}`.

### Output Dictionary Fields

```python
{
    "is_triangle": True,       # False if coincident or collinear
    "type": "isosceles",       # One of: equilateral, right_isosceles, isosceles, right, scalene, coincident, collinear
    "vertex": "C",             # Apex or right-angle vertex name (omitted for equilateral/scalene/degenerate)
    "exact": True,             # True iff evaluated via exact integer/Fraction arithmetic
    "origin_exact": True,      # Aggregated provenance flag from input dicts/points_exact (True, False, or None)
    "is_discrete": True,       # True iff exact rational evaluation was used
    "description": "Exact isosceles triangle at C",
    "sides": {"AB": 1000.0, "AC": 999.978..., "BC": 999.978...},
}
```

### Tagging Point Provenance

By default, untagged `(x, y)` inputs (or dicts without `source`/`exact`) enter exact rational arithmetic if they are Python `int`, `Fraction`, `Decimal`, or `float` values with at most 4 decimal places; inputs with $> 4$ decimal digits (such as freehand pixel/float values or `math.sqrt(3)/2`) enter continuous tolerance mode (`exact=False`).

To explicitly tag user-drawn or snapped points:

```python
from geosolver_core import classify_triangle, snap_to_grid

# Freehand/mouse point -> forces continuous tolerance mode (exact=False)
p_free = {"name": "P", "x": 0.0, "y": 0.0, "source": "free"}
p_typed = {"name": "Q", "x": 4, "y": 0, "source": "typed"}
p_derived = {"name": "R", "x": 0, "y": 3, "source": "midpoint", "parents": [p_free, p_typed]}

res = classify_triangle(p_free, p_typed, p_derived)
assert res["exact"] is False  # Freehand taint propagates from p_free through p_derived

# Restore exactness by snapping coordinates to a grid
sx, sy, src, is_exact = snap_to_grid(3.2, 4.8, grid_step=1.0)
# -> (3, 5, "grid_snap", True)
```

For exact rational coordinates beyond 4 decimal places (e.g. `1/3`), pass `fractions.Fraction` or `decimal.Decimal` values:

```python
from fractions import Fraction
from geosolver_core import classify_triangle

res = classify_triangle((Fraction(0), Fraction(0)), (Fraction(1, 3), Fraction(0)), (Fraction(0), Fraction(1, 3)))
assert res["type"] == "right_isosceles" and res["exact"] is True
```

---

## Exactness Scope

- Coordinates in $\mathbb{Q}^2$ (`int`, `Fraction`, `Decimal`, and exact decimal `float` inputs up to 4 fractional digits) are verified with **exact rational arithmetic** without approximate rounding.
- Irrational constructions (e.g., `(0, 0), (1, 0), (0.5, math.sqrt(3) / 2)` from a compass construction) cannot be represented in $\mathbb{Q}^2$ and fall into continuous tolerance mode (`exact=False`), returning `"equilateral"`.

---

## Running Tests, Examples, and Benchmarks

```bash
# Run unit test suite (zero third-party dependencies)
python -m unittest discover -s tests -v

# Run autograder integration example
python examples/autograder.py

# Run sensitivity, hard-negative, permutation baseline, and decimal lattice benchmarks
python scripts/sensitivity_benchmark.py --all

# Optional (requires sympy): run exhaustive 10x10 / 20x20 grid & SymPy comparison
python scripts/lattice_benchmarks.py
```

---

## Changelog

### v3.3.0
- Replaced the `1e-5` floating-point rounding check in `as_scaled_ints` with exact `Decimal` digit inspection (`no approximate rounding`), fixing edge cases like `(0, 0), (2, 0), (1.000009, 5)` and micro-triangles `(0, 0), (0.000005, 0), (0, 0.000005)`.
- Added `as_exact_rationals` and exact `fractions.Fraction` arithmetic support in `classify_triangle` for arbitrary rational coordinates over $\mathbb{Q}^2$.
- Unified `cos_tol=0.015` across `classify_triangle` and the naive baseline in `scripts/sensitivity_benchmark.py`.
- Repackaged `geosolver-core` as a clean standalone repository with `LICENSE`, `pyproject.toml`, `README.md`, and regression tests.
