"""Design usage factors of the SemiAnalytical S3/U3 method, with the material factor.

The solver scales the in-plane stresses and keeps the lateral pressure fixed. A usage factor times gamma_M is
therefore the design value only without pressure. With pressure the panel is solved again with fy / gamma_M, and
the larger of the two values is used.
"""
import copy
import math


def usage(value):
    """A usage factor as compared with 1: anything that is not a number above -infinity fails (+infinity)."""
    if isinstance(value, (str, bool, type(None))):
        return math.inf
    try:
        number = float(value)
    except (TypeError, ValueError):
        return math.inf
    return value if number > -math.inf else math.inf  # also NaN


def design_usage_note(usage, raw, material_factor):
    """Text after a design usage factor that tells how it follows from the one with the nominal yield stress."""
    if raw is None:
        return ""
    if math.isclose(usage, raw * material_factor, rel_tol=1e-9):
        return f" ({raw:.3f} x {material_factor:.2f})"
    return f" (solved with fy / {material_factor:.2f}; nominal yield {raw:.3f})"


def has_lateral_pressure(structure, pressure_kpa):
    factor = getattr(structure, "_lat_load_factor", None)
    return float(pressure_kpa or 0.0) * (1.0 if factor is None else float(factor)) != 0.0


def with_design_yield(structure, material_factor):
    """Copy of an AllStructure with fy / gamma_M, and therefore the material factor 1."""
    design = copy.deepcopy(structure)
    parts = [part for part in (design, design.Plate, design.Stiffener, design.Girder)
             if part is not None and getattr(part, "_mat_yield", None) is not None]
    for part, reduced in [(part, part.mat_yield / material_factor) for part in parts]:
        part.mat_yield = reduced
        part.mat_factor = 1.0
    return design


def design_usage_factors(solver, structure, pressure_kpa, material_factor, buckling_raw, ultimate_raw, solves=None):
    """Return (buckling UF, ultimate UF, refusal reason) including gamma_M.

    buckling_raw and ultimate_raw are the usage factors already solved with the nominal yield stress. If the solve
    with fy / gamma_M is refused, both design values are infinite. The result of that solve is appended to solves, for its confidence.
    """
    buckling, ultimate = float(usage(buckling_raw)) * material_factor, float(usage(ultimate_raw)) * material_factor
    if material_factor == 1 or not has_lateral_pressure(structure, pressure_kpa):
        return buckling, ultimate, ""
    try:
        solved = solver.solve_anystructure_panel(with_design_yield(structure, material_factor), pressure_kpa)
        if solves is not None:
            solves.append(solved)
        if int(solved.get("valid_prediction", 0)) != 1:
            return math.inf, math.inf, solved.get("invalid_reason") or "unsupported or invalid"
        reduced = float(solved["buckling_usage_factor"]), float(solved["ultimate_usage_factor"])
    except Exception as err:
        return math.inf, math.inf, str(err) or type(err).__name__
    if not all(value > -math.inf for value in reduced):
        return math.inf, math.inf, "no usage factor"
    return max(buckling, reduced[0]), max(ultimate, reduced[1]), ""
