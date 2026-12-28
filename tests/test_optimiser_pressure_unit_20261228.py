"""The optimiser holds the lateral pressure in MPa; the SemiAnalytical predictor and the ML input take kPa."""
import types

import numpy as np
import pytest
from anybuckling.semianalytical import solver as solver_module

from anystruct import calc_structure as calc
from anystruct import example_data as ex
from anystruct import optimize as op
from anystruct import optimize_multiple_window as multiple
from anystruct.semianalytical_design import design_usage_factors

PRESSURE_MPA = 0.12
SEMI = (True, True, True, False, False, False, False, True, False, False)
NUMERIC = (True, True, True, False, False, False, False, False, False, True)
DELTAS = np.array([0.05, 0.004, 0.05, 0.002, 0.05, 0.004])


def _structure():
    values = dict(ex.obj_dict, **{'puls stiffener end': ['Continuous', '']})
    return calc.AllStructure(Plate=calc.CalcScantlings(values), Stiffener=calc.CalcScantlings(values),
                             Girder=None, main_dict=ex.prescriptive_main_dict)


def _bounds(structure):
    span, girder_lg = structure.Plate.span, structure.Plate.girder_lg
    return (np.array([0.7, 0.012, 0.25, 0.010, 0.10, 0.012, span, girder_lg]),
            np.array([0.7, 0.024, 0.40, 0.012, 0.15, 0.016, span, girder_lg]))


def _optimise(structure, pressure_mpa, checks, **kwargs):
    lower, upper = _bounds(structure)
    return op.run_optmizataion(structure, lower, upper, pressure_mpa, DELTAS, algorithm='anysmart', const_chk=checks,
                               processes=1, use_weight_filter=False, material_factor=1.15, **kwargs)


@pytest.fixture
def solver_pressures(monkeypatch):
    """Lateral pressures in MPa of every panel the SemiAnalytical solver is given."""
    seen = []
    real = solver_module.anystructure_panel_inputs

    def spy(calc_object, lat_press=0.0, *args, **kwargs):
        inputs = real(calc_object, lat_press, *args, **kwargs)
        seen.extend(round(panel.pressure, 9) for _, panel in inputs or [])
        return inputs

    monkeypatch.setattr(solver_module, 'anystructure_panel_inputs', spy)
    return seen


@pytest.fixture
def ml_pressures(monkeypatch):
    """The pressure column of every row given to the ML-Numeric predictor; every candidate is accepted."""
    seen = []

    def predict(ml_algo, input_rows, prefix, mat_fac):
        seen.extend(round(float(row[13]), 9) for row in input_rows)
        return np.tile([0.5, 0.5, 1.0], (len(input_rows), 1))

    monkeypatch.setattr(op, '_predict_numeric_uf_group', predict)
    return seen


def test_single_optimisation_gives_the_solver_the_line_pressure(solver_pressures):
    _optimise(_structure(), PRESSURE_MPA, SEMI)
    assert set(solver_pressures) == {PRESSURE_MPA}


def test_single_optimisation_gives_the_ml_input_the_line_pressure(ml_pressures):
    _optimise(_structure(), PRESSURE_MPA, NUMERIC)
    assert set(ml_pressures) == {PRESSURE_MPA}


@pytest.mark.parametrize('checks', [SEMI, NUMERIC])
def test_one_candidate_path_uses_the_line_pressure(checks, solver_pressures, ml_pressures):
    structure = _structure()
    candidate = _bounds(structure)[1]
    op._flat_ml_results_for_candidate(candidate, structure, PRESSURE_MPA, checks)
    assert set(solver_pressures + ml_pressures) == {PRESSURE_MPA}


def test_span_optimisation_gives_each_field_its_own_pressure(solver_pressures):
    objects = [_structure(), _structure()]
    lower, upper = _bounds(objects[0])
    op.any_smart_loop_geometric(lower, upper, DELTAS, objects, [0.05, PRESSURE_MPA], const_chk=SEMI,
                                fat_obj=[None, None], fat_press=[None, None], slamming_press=[0, 0], processes=1)
    assert set(solver_pressures) == {0.05, PRESSURE_MPA}


@pytest.mark.parametrize('checks', [SEMI, NUMERIC])
def test_harmonised_candidates_use_the_line_pressure(checks, solver_pressures, ml_pressures, monkeypatch):
    class _NoPool:
        def __init__(self, *args):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def map(self, function, items):
            return [None for _ in items]

    monkeypatch.setattr(multiple, 'Pool', _NoPool)
    # One candidate is now harmonised without a pool; only the values given to the predictors are looked at here.
    monkeypatch.setattr(multiple, 'helper_harmonizer_multi', lambda item: None)
    structure = _structure()
    lower, upper = _bounds(structure)

    def var(value):
        return types.SimpleNamespace(get=lambda: value)

    names = ('sec_mod', 'min_pl_thk', 'shear_area', 'buckling', 'fatigue', 'slamming', 'local_buckling')
    stub = types.SimpleNamespace(**{f'_new_check_{name}': var(False) for name in names})
    stub._new_check_semi_analytical_buckling = var(checks[7])
    stub._new_check_ml_numeric_buckling = var(checks[9])
    stub._opt_results = {'line1': [structure, None, True, [(True, 'Check OK', list(upper), [])]]}
    stub._line_structure = lambda line: structure
    stub._new_fup = stub._new_fdwn = var(0.5)
    stub._keep_spacing = stub._new_include_builtup_weld = var(False)
    stub._get_selected_material_factor = lambda: 1.15
    stub._get_weld_bias_for_optimization = lambda: 0.0
    stub._get_weld_metric_for_optimization = lambda: 'weld_consumables'
    stub.get_pressure_input = lambda line: {'lateral pressure': PRESSURE_MPA, 'fatigue pressure': None,
                                            'fatigue object': None, 'slamming pressure': 0}
    stub._predict_semi_analytical_for_to_run = types.MethodType(
        multiple.CreateOptimizeMultipleWindow._predict_semi_analytical_for_to_run, stub)

    def numeric(to_run):
        rows = [multiple.CreateOptimizeMultipleWindow._get_ml_input_for_calc_object(stub, item, pressure)
                for item, _x, pressure in to_run]
        return op._predict_numeric_uf_group(None, rows, '', 1.15)

    stub._predict_ml_numeric_for_to_run = numeric
    multiple.CreateOptimizeMultipleWindow.opt_harmonizer_historic(stub)
    assert set(solver_pressures + ml_pressures) == {PRESSURE_MPA}


def test_the_chosen_panel_passes_the_design_check():
    """As the main window: usage factor with gamma_M and the line pressure, at most 1."""
    chosen = _optimise(_structure(), PRESSURE_MPA, SEMI)[0]
    assert chosen is not None
    pressure_kpa = PRESSURE_MPA * 1000
    solved = op.semi_analytical.solve_anystructure_panel(chosen, pressure_kpa)
    buckling, ultimate, refusal = design_usage_factors(
        op.semi_analytical, chosen, pressure_kpa, 1.15, solved['buckling_usage_factor'],
        solved['ultimate_usage_factor'])
    selected = op._puls_selected_method(chosen.Plate.get_puls_method())
    assert not refusal
    assert (buckling if selected == 'buckling' else ultimate) <= 1.0


@pytest.mark.gui
def test_the_chosen_panel_passes_the_main_window_check(monkeypatch):
    """The panel chosen for an example line, put back on that line, is accepted by the main window itself."""
    tk = pytest.importorskip('tkinter')
    from anystruct import main_application

    monkeypatch.setattr(main_application.Application, '_prompt_startup_calculation_mode', lambda self: None)
    root = tk.Tk()
    root.withdraw()
    try:
        app = main_application.Application(root)
        app.open_example()
        app._line_to_struc = {'line3': app._line_to_struc['line3']}
        app._new_buckling_method.set('SemiAnalytical S3/U3')
        line = app._line_to_struc['line3'][0]
        span, girder_lg = line.Plate.span, line.Plate.girder_lg
        pressure = app.get_highest_pressure('line3')['normal'] / 1000
        chosen = op.run_optmizataion(
            line, np.array([0.7, 0.012, 0.25, 0.010, 0.10, 0.012, span, girder_lg]),
            # The flange width up to that of the present section: with 150 mm nothing passes this line.
            np.array([0.7, 0.030, 0.45, 0.012, 0.20, 0.020, span, girder_lg]), pressure / 1000, DELTAS,
            algorithm='anysmart', const_chk=SEMI, processes=1, use_weight_filter=False,
            material_factor=float(app._new_material_factor.get()))[0]
        assert chosen is not None
        app._line_to_struc['line3'][0] = chosen
        state = app.get_color_and_calc_state()['SemiAnalytical']['line3']
        selected = op._puls_selected_method(chosen.Plate.get_puls_method())
        assert state[selected + ' UF'] <= 1.0
    finally:
        root.destroy()


def test_the_solves_use_the_chosen_number_of_processes(monkeypatch):
    """Same candidates, verdicts and optimum; with two processes no solve is left to the calling process."""
    structure = _structure()
    lower, upper = _bounds(structure)

    def run(processes):
        return op.run_optmizataion(structure, lower, upper, PRESSURE_MPA, DELTAS, algorithm='anysmart',
                                   const_chk=SEMI, processes=processes, use_weight_filter=False,
                                   material_factor=1.15)

    def table(result):
        return [(ok, reason, [float(v) for v in x[:6]], [float(u) for u in checks])
                for ok, reason, x, checks in (item[:4] for item in result[-1])]

    serial = run(1)
    calls = []
    real = solver_module._solve_panel
    monkeypatch.setattr(solver_module, '_solve_panel', lambda *args, **kwargs: calls.append(1) or real(*args, **kwargs))
    parallel = run(2)
    assert not calls
    assert table(parallel) == table(serial)
    assert parallel[0].Plate.get_tuple() == serial[0].Plate.get_tuple()
    assert parallel[0].Stiffener.get_tuple() == serial[0].Stiffener.get_tuple()
