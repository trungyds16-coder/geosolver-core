# -*- coding: utf-8 -*-
"""
GeoSolver 2D Core - Pure Mathematical Classification Engine
License: GNU General Public License v3 (GPLv3)
"""

from __future__ import annotations
from decimal import Decimal, InvalidOperation
from fractions import Fraction
import math
from typing import Dict, Tuple, List, Optional, Any, Union
from geosolver_core.provenance import point_provenance_flag, _point_flag, snap_to_grid

NumberLike = Union[int, Fraction, Decimal, float]


def _validate_number(v: Any, label: str) -> NumberLike:
    """Validate and preserve exact numeric types while rejecting bool, strings, None, NaN, and Inf."""
    if isinstance(v, (bool, str, bytes)) or v is None:
        raise ValueError(f"Coordinate '{label}' invalid numeric value: {v!r}")
    if isinstance(v, (int, Fraction)):
        return v
    if isinstance(v, Decimal):
        if not v.is_finite():
            raise ValueError(f"Coordinate '{label}' must be finite (rejected NaN/Inf): {v!r}")
        return v
    try:
        f = float(v)
    except (TypeError, ValueError):
        raise ValueError(f"Coordinate '{label}' invalid numeric value: {v!r}")
    if not math.isfinite(f):
        raise ValueError(f"Coordinate '{label}' must be finite (rejected NaN/Inf): {f}")
    return f


def _finite(v: Any, label: str) -> float:
    """Validate and convert to finite float, strictly rejecting None, bool, strings, Inf, and NaN."""
    num = _validate_number(v, label)
    f = float(num)
    if not math.isfinite(f):
        raise ValueError(f"Coordinate '{label}' must be finite (rejected NaN/Inf): {f}")
    return f


def _to_decimal_and_frac_digits(v: NumberLike) -> Optional[Tuple[Decimal, int]]:
    """Convert an exact or finite numeric value to a normalized Decimal and its fractional digit count."""
    if type(v) is int:
        return Decimal(v), 0
    if isinstance(v, Decimal):
        d = v.normalize()
    elif isinstance(v, float):
        try:
            d = Decimal(str(v)).normalize()
        except InvalidOperation:
            return None
    elif isinstance(v, Fraction):
        # Exact decimal representation exists iff denominator is 2^a * 5^b
        den = v.denominator
        pow2 = 0
        while den % 2 == 0:
            den //= 2
            pow2 += 1
        pow5 = 0
        while den % 5 == 0:
            den //= 5
            pow5 += 1
        if den != 1:
            return None
        k = max(pow2, pow5)
        scale = 10 ** k
        scaled_num = v.numerator * (scale // v.denominator)
        d = (Decimal(scaled_num) / Decimal(scale)).normalize()
    else:
        return None

    exp = d.as_tuple().exponent
    frac_digits = max(0, -int(exp)) if isinstance(exp, int) else 0
    return d, frac_digits


def as_scaled_ints(coords: List[NumberLike], max_k: int = 4) -> Tuple[Optional[List[int]], float]:
    """
    Detect integer lattice coordinates or exact fixed-point decimals up to max_k fractional digits.
    No approximate rounding is performed: values with more than max_k significant decimal digits
    (or non-terminating rational/irrational coordinates) return (None, 1.0).
    """
    parsed: List[Tuple[Decimal, int]] = []
    for raw in coords:
        num = _validate_number(raw, "coord")
        res = _to_decimal_and_frac_digits(num)
        if res is None or res[1] > max_k:
            return None, 1.0
        parsed.append(res)

    k = max((fd for _, fd in parsed), default=0)
    scale = 10 ** k
    scale_dec = Decimal(scale)
    return [int(d * scale_dec) for d, _ in parsed], float(scale)


def as_exact_rationals(
    coords: List[NumberLike],
    max_float_decimals: int = 4,
    allow_arbitrary_float_decimals: bool = False,
) -> Optional[List[Fraction]]:
    """
    Convert coordinates to exact Fraction values over Q^2 when exactness is supported.
    - int, Fraction, and Decimal inputs are always represented exactly in Q^2.
    - float inputs are parsed via Decimal(str(v)).normalize() and accepted when they have at most
      max_float_decimals fractional digits, or when allow_arbitrary_float_decimals=True
      (explicit exact provenance). Otherwise returns None to trigger tolerance mode.
    """
    rationals: List[Fraction] = []
    for raw in coords:
        num = _validate_number(raw, "coord")
        if type(num) is int:
            rationals.append(Fraction(num, 1))
        elif isinstance(num, Fraction):
            rationals.append(num)
        elif isinstance(num, Decimal):
            rationals.append(Fraction(num))
        elif isinstance(num, float):
            try:
                d = Decimal(str(num)).normalize()
            except InvalidOperation:
                return None
            exp = d.as_tuple().exponent
            frac_digits = max(0, -int(exp)) if isinstance(exp, int) else 0
            if not allow_arbitrary_float_decimals and frac_digits > max_float_decimals:
                return None
            rationals.append(Fraction(d))
        else:
            return None
    return rationals


def classify_triangle(
    pA: Union[Dict[str, Any], Tuple[NumberLike, NumberLike], List[NumberLike]],
    pB: Union[Dict[str, Any], Tuple[NumberLike, NumberLike], List[NumberLike]],
    pC: Union[Dict[str, Any], Tuple[NumberLike, NumberLike], List[NumberLike]],
    points_exact: Optional[bool] = None,
    tol_rel: float = 0.006,
    cos_tol: float = 0.015,
) -> Dict[str, Any]:
    """
    Pure geometric triangle classifier (zero GUI / third-party dependencies).
    Guarantees vertex-permutation invariance and apex equivariance.
    Evaluates provenance through the Directed Acyclic Graph (DAG) dependency engine.
    """
    def extract_pt(p: Any, default_name: str) -> Tuple[NumberLike, NumberLike, float, float, str, Optional[bool]]:
        if p is None:
            raise ValueError(f"Point coordinate cannot be None: {p!r}")
        if isinstance(p, dict):
            if "x" not in p or "y" not in p:
                raise ValueError(f"Point dict missing 'x' or 'y': {p}")
            provenance = point_provenance_flag(p)
            rx = _validate_number(p["x"], "x")
            ry = _validate_number(p["y"], "y")
            return rx, ry, float(rx), float(ry), str(p.get("name") or default_name), provenance
        if not isinstance(p, (list, tuple)) or len(p) < 2:
            raise ValueError(f"Point must be a dict or sequence of at least 2 numbers: {p!r}")
        rx = _validate_number(p[0], "x")
        ry = _validate_number(p[1], "y")
        return rx, ry, float(rx), float(ry), default_name, None

    rxA, ryA, xA, yA, nA, exA = extract_pt(pA, "A")
    rxB, ryB, xB, yB, nB, exB = extract_pt(pB, "B")
    rxC, ryC, xC, yC, nC, exC = extract_pt(pC, "C")

    # Any non-exact (freehand/dragged) vertex forces continuous tolerance mode
    pt_flags = [exA, exB, exC]
    if any(f is False for f in pt_flags) or points_exact is False:
        user_declared_exact = False
    elif points_exact is True or all(f is True for f in pt_flags):
        user_declared_exact = True
    else:
        user_declared_exact = None

    u_AB = (xB - xA, yB - yA)
    u_AC = (xC - xA, yC - yA)
    u_BC = (xC - xB, yC - yB)

    c_sq = u_AB[0]**2 + u_AB[1]**2
    b_sq = u_AC[0]**2 + u_AC[1]**2
    a_sq = u_BC[0]**2 + u_BC[1]**2

    c_len = math.sqrt(c_sq)  # AB
    b_len = math.sqrt(b_sq)  # AC
    a_len = math.sqrt(a_sq)  # BC

    cross = u_AB[0] * u_AC[1] - u_AB[1] * u_AC[0]

    exact_coords: Optional[List[Union[int, Fraction]]] = None
    if user_declared_exact is not False:
        raw_coords: List[NumberLike] = [rxA, ryA, rxB, ryB, rxC, ryC]
        if all(type(v) is int for v in raw_coords):
            exact_coords = raw_coords  # Fast path for pure Python int coordinates
        else:
            exact_coords = as_exact_rationals(
                raw_coords,
                max_float_decimals=4,
                allow_arbitrary_float_decimals=(user_declared_exact is True),
            )

    is_discrete = exact_coords is not None

    if is_discrete:
        ex_xA, ex_yA, ex_xB, ex_yB, ex_xC, ex_yC = exact_coords  # type: ignore[misc]
        s_uAB = (ex_xB - ex_xA, ex_yB - ex_yA)
        s_uAC = (ex_xC - ex_xA, ex_yC - ex_yA)
        s_uBC = (ex_xC - ex_xB, ex_yC - ex_yB)
        is_coincident = (s_uAB == (0, 0)) or (s_uAC == (0, 0)) or (s_uBC == (0, 0))
        is_collinear = (s_uAB[0] * s_uAC[1] - s_uAB[1] * s_uAC[0] == 0)
    else:
        l_max = max(a_len, b_len, c_len)
        if l_max < 1e-12:
            is_coincident = True
        else:
            is_coincident = (c_len / l_max < 1e-6) or (b_len / l_max < 1e-6) or (a_len / l_max < 1e-6)
        rel_cross = abs(cross) / (l_max * l_max) if l_max > 1e-12 else 0.0
        is_collinear = (rel_cross < 1e-5)

    if is_coincident:
        return {"is_triangle": False, "type": "coincident", "exact": False, "origin_exact": user_declared_exact, "is_discrete": is_discrete, "description": "Coincident points", "sides": {"AB": c_len, "AC": b_len, "BC": a_len}}
    if is_collinear:
        return {"is_triangle": False, "type": "collinear", "exact": False, "origin_exact": user_declared_exact, "is_discrete": is_discrete, "description": "Collinear points", "sides": {"AB": c_len, "AC": b_len, "BC": a_len}}

    l_max = max(a_len, b_len, c_len)
    l_min = min(a_len, b_len, c_len)

    diff_AB_AC = 0.0
    diff_BA_BC = 0.0
    diff_CA_CB = 0.0

    if is_discrete:
        d2_AB = s_uAB[0]**2 + s_uAB[1]**2
        d2_AC = s_uAC[0]**2 + s_uAC[1]**2
        d2_BC = s_uBC[0]**2 + s_uBC[1]**2

        eq_AB_AC = (d2_AB == d2_AC)
        eq_BA_BC = (d2_AB == d2_BC)
        eq_CA_CB = (d2_AC == d2_BC)

        # Gauss-Shoelace area theorem: Equilateral triangle is provably unreachable on Q^2
        if eq_AB_AC and eq_BA_BC and eq_CA_CB:
            raise AssertionError("Equilateral triangle is provably impossible on Q^2 by Gauss-Shoelace area theorem")
        is_equilateral = False

        dot_A = s_uAB[0] * s_uAC[0] + s_uAB[1] * s_uAC[1]
        dot_B = -s_uAB[0] * s_uBC[0] - s_uAB[1] * s_uBC[1]
        dot_C = s_uAC[0] * s_uBC[0] + s_uAC[1] * s_uBC[1]

        perp_A = (dot_A == 0)
        perp_B = (dot_B == 0)
        perp_C = (dot_C == 0)
    else:
        max_AB_AC = max(c_len, b_len)
        max_BA_BC = max(c_len, a_len)
        max_CA_CB = max(b_len, a_len)

        eq_AB_AC = (abs(c_len - b_len) <= tol_rel * max_AB_AC) if max_AB_AC > 1e-12 else True
        eq_BA_BC = (abs(c_len - a_len) <= tol_rel * max_BA_BC) if max_BA_BC > 1e-12 else True
        eq_CA_CB = (abs(b_len - a_len) <= tol_rel * max_CA_CB) if max_CA_CB > 1e-12 else True

        diff_AB_AC = abs(c_len - b_len) / max_AB_AC if max_AB_AC > 1e-12 else 0.0
        diff_BA_BC = abs(c_len - a_len) / max_BA_BC if max_BA_BC > 1e-12 else 0.0
        diff_CA_CB = abs(b_len - a_len) / max_CA_CB if max_CA_CB > 1e-12 else 0.0

        is_equilateral = ((l_max - l_min) <= tol_rel * l_max) if l_max > 1e-12 else False

        dot_A = u_AB[0] * u_AC[0] + u_AB[1] * u_AC[1]
        dot_B = -u_AB[0] * u_BC[0] - u_AB[1] * u_BC[1]
        dot_C = u_AC[0] * u_BC[0] + u_AC[1] * u_BC[1]

        perp_A = (abs(dot_A / (c_len * b_len)) <= cos_tol)
        perp_B = (abs(dot_B / (c_len * a_len)) <= cos_tol)
        perp_C = (abs(dot_C / (b_len * a_len)) <= cos_tol)

    # Specificity Hierarchy: Equilateral > Right-Isosceles > Isosceles > Right > Scalene
    if is_equilateral:
        desc = "Exact equilateral triangle" if is_discrete else "Approximate equilateral triangle"
        return {"is_triangle": True, "type": "equilateral", "exact": is_discrete, "origin_exact": user_declared_exact, "is_discrete": is_discrete, "description": desc, "sides": {"AB": c_len, "AC": b_len, "BC": a_len}}

    opp_A = d2_BC if is_discrete else a_sq
    opp_B = d2_AC if is_discrete else b_sq
    opp_C = d2_AB if is_discrete else c_sq

    # 1. Right-Isosceles: candidate key sorted strictly by label-free (diff_leg, opposite_squared_side)
    ri_candidates = []
    if perp_A and eq_AB_AC: ri_candidates.append((diff_AB_AC, opp_A, nA))
    if perp_B and eq_BA_BC: ri_candidates.append((diff_BA_BC, opp_B, nB))
    if perp_C and eq_CA_CB: ri_candidates.append((diff_CA_CB, opp_C, nC))

    if ri_candidates:
        ri_candidates.sort(key=lambda item: (item[0], item[1]))
        best_apex = ri_candidates[0][2]
        desc = f"Exact right-isosceles triangle at {best_apex}" if is_discrete else f"Approximate right-isosceles triangle at {best_apex}"
        return {"is_triangle": True, "type": "right_isosceles", "vertex": best_apex, "exact": is_discrete, "origin_exact": user_declared_exact, "is_discrete": is_discrete, "description": desc, "sides": {"AB": c_len, "AC": b_len, "BC": a_len}}

    # 2. Isosceles: candidate key sorted strictly by label-free (diff_leg, opposite_squared_side)
    iso_candidates = []
    if eq_AB_AC: iso_candidates.append((diff_AB_AC, opp_A, nA))
    if eq_BA_BC: iso_candidates.append((diff_BA_BC, opp_B, nB))
    if eq_CA_CB: iso_candidates.append((diff_CA_CB, opp_C, nC))

    if iso_candidates:
        iso_candidates.sort(key=lambda item: (item[0], item[1]))
        best_apex = iso_candidates[0][2]
        desc = f"Exact isosceles triangle at {best_apex}" if is_discrete else f"Approximate isosceles triangle at {best_apex}"
        return {"is_triangle": True, "type": "isosceles", "vertex": best_apex, "exact": is_discrete, "origin_exact": user_declared_exact, "is_discrete": is_discrete, "description": desc, "sides": {"AB": c_len, "AC": b_len, "BC": a_len}}

    # 3. Right: candidate key sorted strictly by label-free (cosine_deviation, opposite_squared_side)
    right_candidates = []
    if perp_A: right_candidates.append((abs(dot_A / (c_len * b_len)) if not is_discrete else 0.0, opp_A, nA))
    if perp_B: right_candidates.append((abs(dot_B / (c_len * a_len)) if not is_discrete else 0.0, opp_B, nB))
    if perp_C: right_candidates.append((abs(dot_C / (b_len * a_len)) if not is_discrete else 0.0, opp_C, nC))

    if right_candidates:
        right_candidates.sort(key=lambda item: (item[0], item[1]))
        best_apex = right_candidates[0][2]
        desc = f"Exact right triangle at {best_apex}" if is_discrete else f"Approximate right triangle at {best_apex}"
        return {"is_triangle": True, "type": "right", "vertex": best_apex, "exact": is_discrete, "origin_exact": user_declared_exact, "is_discrete": is_discrete, "description": desc, "sides": {"AB": c_len, "AC": b_len, "BC": a_len}}

    desc = "Scalene triangle"
    return {"is_triangle": True, "type": "scalene", "exact": is_discrete, "origin_exact": user_declared_exact, "is_discrete": is_discrete, "description": desc, "sides": {"AB": c_len, "AC": b_len, "BC": a_len}}
