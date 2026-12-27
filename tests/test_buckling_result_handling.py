"""Regression tests for the 2026-12-27 buckling verification: stress scaling, failed results and the material factor."""
import copy
import math

import pytest

import anystruct.calculate_semianalytical as semi
import anystruct.fe_plate_fields as fields
import anystruct.optimize as op
from anystruct.api import CylStru, FlatStru


# ---- axial stress of a cylinder candidate ------------------------------------------------------------------------
STRESSES = [-30e6, -10e6, 5e6, 4e6, 2e6]
STIFFENER = (0.2, 0.01, 0.1, 0.015)         # hw, tw, b, tf


@pytest.mark.parametrize("shape", [
    (0.02, 2.0, 0.5, 0, 0, 0, 0),           # curved panel without longitudinal stiffeners
    (0.02, 2.0, 0.0, 0, 0, 0, 0),
    (0.02, 2.0, math.nan, 0, 0, 0, 0),      # complete cylinder: the panel width is not used
    (0.02, 2.0, 0.5, *STIFFENER)])
def test_unchanged_cylinder_candidate_keeps_its_stresses(shape):
    assert op.stress_scaling_cylinder(shape, shape, STRESSES) == pytest.approx(STRESSES, rel=1e-12)


def test_doubled_shell_thickness_halves_the_axial_stress_without_stiffeners():
    scaled = op.stress_scaling_cylinder((0.01, 2.0, 0.5, 0, 0, 0, 0), (0.02, 2.0, 0.5, 0, 0, 0, 0), STRESSES)
    assert scaled[0] == pytest.approx(STRESSES[0] / 2, rel=1e-12)


def test_axial_stress_follows_shell_plus_smeared_stiffener():
    area = 0.2 * 0.01 + 0.1 * 0.015
    scaled = op.stress_scaling_cylinder((0.01, 2.0, 0.5, *STIFFENER), (0.02, 2.0, 0.7, *STIFFENER), STRESSES)
    assert scaled[0] == pytest.approx(STRESSES[0] * (0.01 + area / 0.5) / (0.02 + area / 0.7), rel=1e-12)


def _curved_panel():
    panel = CylStru("Unstiffened panel")
    panel.set_material(mat_yield=355, emodule=210000, material_factor=1.15, poisson=0.3)
    panel.set_imperfection()
    panel.set_fabrication_method()
    panel.set_end_cap_pressure_included_in_stress()
    panel.set_uls_or_als()
    panel.set_length_between_girder(3000)
    panel.set_panel_spacing(500)
    panel.set_shell_geometry(radius=2000, thickness=20, tot_length_of_shell=9000, distance_between_rings=3000)
    panel.set_shell_buckling_parmeters()
    panel.set_stresses(sasd=-30)
    return panel


def test_unchanged_curved_panel_candidate_keeps_its_usage_factor():
    panel = _curved_panel()._CylinderMain
    candidate = op.create_new_cylinder_obj(panel, [[0.02, 2.0, 3.0, 3.0, 9.0, 0.5, math.nan, math.nan]])
    assert candidate.sasd == pytest.approx(-30e6)
    before, after = (item.get_utilization_factors()["Unstiffened shell"] for item in (panel, candidate))
    assert after == pytest.approx(before) and before > 0


# ---- failed cylinders --------------------------------------------------------------------------------------------
@pytest.mark.parametrize("failed", [math.inf, math.nan])
def test_failed_cylinder_check_governs(failed):
    result = {"Unstiffened shell": 0.4, "Ring stiffened shell": failed, "Heavy ring frame": None}
    assert fields._selected_uf_from_buckling_result({"field_id": "a", "result": result}) == math.inf


def test_failed_column_check_governs_only_when_it_applies():
    result = {"Unstiffened shell": 0.4, "Column stability UF": math.inf, "Need to check column buckling": True}
    assert fields._selected_uf_from_buckling_result({"result": result}) == math.inf
    result["Need to check column buckling"] = False
    assert fields._selected_uf_from_buckling_result({"result": result}) == 0.4


def test_absent_cylinder_checks_are_not_failures():
    result = {"Unstiffened shell": 0.4, "Ring stiffened shell": None, "Heavy ring frame": None}
    assert fields._selected_uf_from_buckling_result({"result": result}) == 0.4
    assert fields._selected_uf_from_buckling_result({"result": {"Unstiffened shell": None}}) is None


@pytest.mark.parametrize("values", [{"field_1": math.inf, "field_2": 0.5}, {"field_1": math.inf, "field_2": math.inf}])
def test_failed_field_is_coloured_and_labelled_as_failed(values):
    plt = pytest.importorskip("matplotlib.pyplot")
    norm, cmap = fields._usage_colour_scale(plt, values, "tab20")
    assert norm is not None
    assert fields._usage_colour(values["field_1"], norm, cmap) == cmap(1.0)
    assert fields._usage_colour(None, norm, cmap) == "0.82"
    assert fields._usage_label("1", values["field_1"]) == "1\nFAIL"
    assert fields._usage_label("1", 0.5) == "1\n0.50"
    assert fields._usage_label("1", None) == "1"


# ---- material factor with lateral pressure -----------------------------------------------------------------------
def _flat(pressure, fy=355.0, material_factor=1.15, sigma_x=120.0):
    panel = FlatStru("Flat plate, stiffened")
    panel.set_material(mat_yield=fy, emodule=210000, material_factor=material_factor, poisson=0.3)
    panel.set_plate_geometry(spacing=600, thickness=10, span=3000)
    panel.set_stresses(pressure=pressure, sigma_x1=sigma_x, sigma_x2=sigma_x)
    panel.set_stiffener(hw=250, tw=10, bf=100, tf=15, stf_type="T", spacing=600)
    panel.set_fixation_parameters()
    panel.set_puls_parameters(sp_or_up="SP", puls_boundary="Int")
    panel.set_buckling_parameters(calculation_method="SemiAnalytical S3/U3", buckling_acceptance="ultimate")
    return panel


def _raw(panel):
    solved = semi.solve_anystructure_panel(panel._FlatStructure, panel._design_pressure_kpa())
    return solved["buckling_usage_factor"], solved["ultimate_usage_factor"]


def test_design_usage_with_pressure_is_solved_with_reduced_yield():
    from anystruct.semianalytical_design import design_usage_factors
    nominal, reduced = _flat(0.2), _flat(0.2, fy=355.0 / 1.15)
    raw, expected = _raw(nominal), _raw(reduced)
    assert expected[1] > raw[1] * 1.15 * 1.02           # otherwise the case shows nothing
    buckling, ultimate, refusal = design_usage_factors(semi, nominal._FlatStructure, 200.0, 1.15, *raw)
    assert refusal == ""
    assert buckling == pytest.approx(max(raw[0] * 1.15, expected[0]), rel=1e-9)
    assert ultimate == pytest.approx(expected[1], rel=1e-9)
    assert nominal._FlatStructure.Plate.mat_yield == pytest.approx(355e6)      # the caller's structure is untouched


@pytest.mark.parametrize("pressure, gamma", [(0.0, 1.15), (0.2, 1.0)])
def test_design_usage_is_the_plain_product_without_pressure_or_factor(pressure, gamma):
    from anystruct.semianalytical_design import design_usage_factors
    structure = _flat(pressure)._FlatStructure
    assert design_usage_factors(None, structure, pressure * 1000, gamma, 0.5, 0.6) == (0.5 * gamma, 0.6 * gamma, "")


def test_refused_design_solve_is_not_acceptable():
    from anystruct.semianalytical_design import design_usage_factors

    class Refusing:
        @staticmethod
        def solve_anystructure_panel(*_args):
            return {"valid_prediction": 0, "invalid_reason": "no solution"}

    result = design_usage_factors(Refusing, _flat(0.2)._FlatStructure, 200.0, 1.15, 0.5, 0.6)
    assert result == (math.inf, math.inf, "no solution")


@pytest.mark.parametrize("method, column", [("buckling", 0), ("ultimate", 1)])
@pytest.mark.parametrize("pressure", [0.0, 0.1, 0.2])
def test_optimiser_accepts_exactly_what_the_design_check_accepts(method, column, pressure):
    from anystruct.semianalytical_design import design_usage_factors
    for sigma_x in (60.0, 100.0, 110.0, 120.0, 150.0):
        panel = _flat(pressure, sigma_x=sigma_x)
        panel.set_buckling_parameters(buckling_acceptance=method)
        design = design_usage_factors(semi, panel._FlatStructure, pressure * 1000, 1.15, *_raw(panel))[column]
        candidate = [panel._FlatStructure, None]
        single = op._predict_semi_analytical_uf(candidate, pressure * 1000, cache={})
        batch = op._predict_semi_analytical_uf_batch([(copy.deepcopy(candidate), None, pressure * 1000)], 0.87)[0]
        for vector in (single, batch):
            accepted = vector[2] == 1 and vector[column] / vector[3] < 1
            assert accepted == (design < 1), (sigma_x, design, vector)


# ---- wrapper input, now taken from ANYbuckling -------------------------------------------------------------------
def test_wrapper_classes_are_the_anybuckling_ones():
    import anybuckling.api as source
    assert issubclass(FlatStru, source.FlatStru) and issubclass(CylStru, source.CylStru)


def test_sniped_support_reaches_the_semi_analytical_solver():
    panel = _flat(0.0)
    panel.set_buckling_parameters(stiffener_support="Sniped")
    assert panel._FlatStructure.Stiffener.get_puls_stf_end() == "Sniped"


def test_omitted_stiffener_spacing_follows_the_plate():
    def usage(**spacing):
        panel = _flat(0.0)
        panel.set_plate_geometry(spacing=800, thickness=10, span=3000)
        panel.set_stiffener(hw=250, tw=10, bf=100, tf=15, stf_type="T", **spacing)
        return panel.get_buckling_results()["ultimate UF"]
    assert usage() == pytest.approx(usage(spacing=800), rel=1e-12)


def test_flat_bar_has_no_flange():
    def usage(**flange):
        panel = _flat(0.0)
        panel.set_stiffener(hw=200, tw=12, stf_type="FB", spacing=600, **flange)
        return panel.get_buckling_results()["ultimate UF"]
    assert usage() == pytest.approx(usage(bf=0, tf=0), rel=1e-12)


def test_forces_follow_a_later_thickness_change():
    def cylinder(first, last):
        shell = CylStru("Unstiffened shell")
        shell.set_material()
        shell.set_shell_geometry(radius=2000, thickness=first, tot_length_of_shell=9000, distance_between_rings=3000)
        shell.set_forces(Nsd=-5000)
        shell.set_shell_geometry(radius=2000, thickness=last, tot_length_of_shell=9000, distance_between_rings=3000)
        shell.set_length_between_girder(3000)
        shell.set_shell_buckling_parmeters()
        return shell.get_buckling_results()["Unstiffened shell"]
    assert cylinder(20, 10) == pytest.approx(cylinder(10, 10), rel=1e-9)


def test_machine_learning_method_is_still_offered_and_can_be_selected():
    panel = _flat(0.1)
    assert "ML-Numeric (PULS based)" in panel.get_available_buckling_methods()
    panel.set_buckling_parameters(calculation_method="ML-Numeric (PULS based)", buckling_acceptance="buckling",
                                  stiffener_support="Sniped", ml_algo={})
    result = panel.get_buckling_results()
    assert result["method"] == "ML-Numeric (PULS based)" and result["selected UF"] == math.inf
    assert panel._FlatStructure._stf_end_support == "Sniped"
    assert panel._FlatStructure.method == "buckling"
    assert panel.get_buckling_results("DNV-RP-C201 - prescriptive")["Plate"]


# ---- review round 1 ----------------------------------------------------------------------------------------------
REFUSED = {"method": "SemiAnalytical S3/U3", "buckling UF": math.inf, "ultimate UF": math.inf, "selected UF": math.inf,
           "available": False, "error": "slenderness", "plate lateral pressure UF": 0.23}


def test_refused_calculation_has_no_usage_factor():
    assert fields._selected_uf_from_buckling_result({"field_id": "a", "result": REFUSED}) is None
    solved = {**REFUSED, "selected UF": 0.7, "ultimate UF": 0.7, "available": True, "plate lateral pressure UF": 0.9}
    assert fields._selected_uf_from_buckling_result({"field_id": "a", "result": solved}) == 0.7


def test_refused_field_is_reported_as_unavailable(monkeypatch):
    monkeypatch.setattr(FlatStru, "get_buckling_results", lambda self, **_kwargs: dict(REFUSED))
    from tests.test_fe_cylinder_fields import _orthogonally_stiffened_cylinder
    field = fields.infer_cylinder_fields(_orthogonally_stiffened_cylinder())[0]
    stress = fields.CylinderStress(field.field_id, -10.0, 0.0, 0.0, 0.0, 1, "test")
    record = fields.calculate_cylinder_buckling([field], [stress], calculation_method="SemiAnalytical S3/U3",
                                                pressure_mpa=0.01)[0]
    assert record["available"] is False and record["usage_factor"] is None and record["error"] == "slenderness"


@pytest.mark.parametrize("name", ["float32", "float64"])
@pytest.mark.parametrize("value", ["nan", "inf"])
def test_failed_numpy_values_govern(name, value):
    number = getattr(pytest.importorskip("numpy"), name)(value)
    result = {"Unstiffened shell": 0.3, "Ring stiffened shell": number}
    assert fields._selected_uf_from_buckling_result({"result": result}) == math.inf


def test_candidate_at_the_acceptance_limit_is_not_solved_again():
    def predict(_rows):
        raise AssertionError("solved again")
    structure = _flat(0.2)._FlatStructure
    vector = op._with_design_yield_usage([([structure, None], 200.0)], [[0.5, 0.5, 1.0, 0.5]], predict)[0]
    assert list(vector) == [0.5, 0.5, 1.0, 0.5]


# ---- review round 2 ----------------------------------------------------------------------------------------------
class _Panel:
    field_id = "field_1"
    usage_factor = 0.657

    def __init__(self, **result):
        self.buckling_result = {"result": {"selected UF": 0.657, **result}}


def test_failed_plate_pressure_check_is_shown_next_to_the_usage_factor():
    failed = _Panel(**{"plate lateral pressure UF": 1.009337, "plate lateral pressure OK": False})
    assert fields.failed_separate_check(failed) == "plate bending under lateral pressure, UF 1.0093"
    lines = fields.format_panel_buckling_details(failed).splitlines()
    governing = next(i for i, line in enumerate(lines) if line.startswith("Governing UF"))
    assert lines[governing + 1] == "SEPARATE CHECK FAILED: plate bending under lateral pressure, UF 1.0093"


def test_passed_or_absent_plate_pressure_check_adds_nothing():
    passed = _Panel(**{"plate lateral pressure UF": 0.9, "plate lateral pressure OK": True})
    for panel in (passed, _Panel(), None):
        assert fields.failed_separate_check(panel) is None
    assert "SEPARATE CHECK" not in fields.format_panel_buckling_details(passed)


def test_field_with_failed_pressure_check_has_the_colour_of_a_failed_field():
    from types import SimpleNamespace
    main = pytest.importorskip("anystruct.main_application")
    app = SimpleNamespace(_fea_color_code=SimpleNamespace(get=lambda: True), _fea_uf_color_limits=lambda: (0.0, 1.0))
    colour = lambda panel: main.Application._fea_panel_canvas_color(app, panel, 0)
    failed, passed = _Panel(**{"plate lateral pressure OK": False, "plate lateral pressure UF": 1.01}), _Panel()
    at_limit = _Panel()
    at_limit.usage_factor = 1.0
    assert colour(failed) == colour(at_limit) != colour(passed)
    failed.usage_factor = None          # the solver refused the panel, but the pressure check failed for certain
    assert colour(failed) == colour(at_limit)
    unavailable = _Panel()
    unavailable.usage_factor = None
    assert colour(unavailable) == colour(None) == "#d9d9d9"


def test_design_usage_note_only_shows_a_product_that_is_true():
    from anystruct.semianalytical_design import design_usage_note
    assert design_usage_note(0.575, 0.5, 1.15) == " (0.500 x 1.15)"
    assert design_usage_note(1.029, 0.803, 1.15) == " (solved with fy / 1.15; nominal yield 0.803)"
    assert design_usage_note(0.575, None, 1.15) == ""
