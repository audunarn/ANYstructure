"""Fixes from the third review round of the solver update."""
import io
import math
import types

import numpy as np
import pytest

from anystruct import calc_structure as calc
from anystruct import example_data as ex
from anystruct import optimize as op
from anystruct import optimize_multiple_window as multiple
from anystruct import solver_feedback
from anystruct.semianalytical_design import design_usage_factors

SEMI = (True, True, True, False, False, False, False, True, False, False)
NUMERIC = (True, True, True, False, False, False, False, False, False, True)
PRESCRIPTIVE = (True, True, False, True, False, False, False, False, False, False)
NO_BUCKLING = (True, True, False, False, False, False, False, False, False, False)
DELTAS = np.array([0.05, 0.004, 0.05, 0.002, 0.05, 0.004])
BAD = [math.nan, None, -math.inf]


def _values(**changes):
    return dict(ex.obj_dict, **dict({'puls stiffener end': ['Continuous', '']}, **changes))


def _structure(girder=False, **changes):
    values = _values(**changes)
    # A girder strong enough to pass the prescriptive check.
    deep = dict(values, stf_web_height=[0.9, 'm'], stf_web_thk=[0.025, 'm'], stf_flange_width=[0.35, 'm'],
                stf_flange_thk=[0.04, 'm'])
    girder_obj = calc.CalcScantlings(deep) if girder else None
    return calc.AllStructure(Plate=calc.CalcScantlings(values), Stiffener=calc.CalcScantlings(values),
                             Girder=girder_obj, main_dict=ex.prescriptive_main_dict)


def _x(structure, plate_thk=0.024, web_h=0.4):
    return [0.7, plate_thk, web_h, 0.012, 0.15, 0.02, structure.Plate.span, structure.Plate.girder_lg]


def _optimise(structure, checks, pressure=0.0, material_factor=1.15, algorithm='anysmart', x=None, **kwargs):
    x = np.array(_x(structure) if x is None else x)
    return op.run_optmizataion(structure, x, x, pressure, DELTAS, algorithm=algorithm, const_chk=checks,
                               processes=1, use_weight_filter=False, material_factor=material_factor, **kwargs)


def _state(obj, seen=None):
    """Everything an object holds, for comparison before and after a run."""
    seen = set() if seen is None else seen
    if isinstance(obj, (str, bytes, int, bool, type(None))):
        return obj
    if isinstance(obj, (float, np.floating)):
        return repr(float(obj))
    if id(obj) in seen:
        return 'seen'
    seen = seen | {id(obj)}
    if isinstance(obj, dict):
        return {str(key): _state(value, seen) for key, value in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_state(value, seen) for value in obj]
    if isinstance(obj, np.ndarray):
        return [_state(value, seen) for value in obj.tolist()]
    if hasattr(obj, '__dict__') and type(obj).__module__.startswith(('anystruct', 'ANYstructure', 'anybuckling')):
        return {'type': type(obj).__name__, **_state(vars(obj), seen)}
    return type(obj).__name__


# -- 1. a run does not change the model ------------------------------------------------------------------------------
@pytest.mark.parametrize('outcome', ['refused', 'failed', 'successful'])
def test_a_run_does_not_change_the_structure_it_is_given(outcome):
    structure = _structure()
    structure.lat_press = 0.0
    before = _state(structure)
    if outcome == 'refused':
        with pytest.raises(ValueError):
            _optimise(structure, SEMI, material_factor=0.8, algorithm='random')
    else:
        result = _optimise(structure, NO_BUCKLING, pressure=0.05, material_factor=0.8,
                           x=_x(structure, 0.024 if outcome == 'successful' else 0.001, 0.4))
        assert (result[0] is not None) is (outcome == 'successful')
    assert _state(structure) == before


def test_a_span_run_does_not_change_the_structures_it_is_given():
    objects = [_structure(), _structure()]
    before = _state(objects)
    x = np.array(_x(objects[0]))
    op.run_optmizataion(objects, x, x, [0.05, 0.05], DELTAS, algorithm='anysmart', const_chk=NO_BUCKLING,
                        is_geometric=True, fatigue_obj=[None, None], fat_press_ext_int=[None, None],
                        slamming_press=[0, 0], processes=1, min_max_span=(2, 3), tot_len=8, frame_distance=None,
                        opt_girder_prop=(0.018, 0.25, 0.015, 0.1, 0.015, 1.2, 1),
                        material_factor=0.8)
    assert _state(objects) == before


def test_a_cylinder_run_does_not_change_the_structure_it_is_given(monkeypatch):
    seen = []

    def loop(initial_structure_obj=None, **kwargs):
        initial_structure_obj.LongStfObj.stiffener_type = 'T'
        seen.append(initial_structure_obj)

    monkeypatch.setattr(op, 'any_smart_loop_cylinder', loop)
    cylinder = types.SimpleNamespace(LongStfObj=types.SimpleNamespace(stiffener_type='FB'))
    op.run_optmizataion(cylinder, [0], [0], 0, [0], cylinder=True, use_weight_filter=False)
    assert seen and cylinder.LongStfObj.stiffener_type == 'FB'


# -- 2. checks that are not run are said ------------------------------------------------------------------------------
def _ok_reasons(result):
    return [item[1] for item in result[-1] if item[0] is True]


@pytest.mark.parametrize('checks', [SEMI, NUMERIC], ids=['semi', 'numeric'])
def test_a_girder_panel_without_its_buckling_check_is_not_check_ok(checks):
    result = _optimise(_structure(girder=True), checks)
    assert result[0] is not None, 'a warning, not a refusal'
    reasons = _ok_reasons(result)
    assert reasons and all('NOT checked' in reason and 'Buckling' in reason for reason in reasons)
    text = ' '.join(solver_feedback.not_checked_lines([('', result[0])]))
    assert 'Buckling NOT checked' in text and 'prescriptive' in text and 'girder' in text


def test_a_girder_panel_in_a_span_optimisation_is_marked():
    objects = [_structure(girder=True)]
    x = np.array(_x(objects[0]))
    results = op.any_smart_loop(x, x, DELTAS, objects[0], 0.0, const_chk=SEMI, processes=1)
    assert 'Buckling NOT checked' in ' '.join(solver_feedback.not_checked_lines([('', results[0])]))


def test_the_prescriptive_girder_panel_is_check_ok():
    result = _optimise(_structure(girder=True), PRESCRIPTIVE)
    assert result[0] is not None and set(_ok_reasons(result)) == {'Check OK'}
    assert not solver_feedback.not_checked_lines([('', result[0])])


@pytest.mark.parametrize('index, word, stiffened', [(2, 'Shear area', False), (4, 'Fatigue', True)])
def test_a_chosen_check_that_is_not_run_is_said(index, word, stiffened):
    checks = list(NO_BUCKLING)
    checks[index] = True
    structure = _structure()
    if not stiffened:  # shear area is that of the stiffener
        checks[0] = False  # section modulus is not run without one either; it has its own note
        structure = calc.AllStructure(Plate=structure.Plate, Stiffener=None, Girder=None,
                                      main_dict=ex.prescriptive_main_dict)
    result = _optimise(structure, tuple(checks))
    assert all(f'NOT checked: {word}' in reason for reason in _ok_reasons(result))
    assert word + ' NOT checked' in ' '.join(solver_feedback.not_checked_lines([('', result[0])]))


@pytest.mark.parametrize('algorithm', ['anysmart', 'scipy_de'])
def test_every_flat_search_says_what_was_not_checked(algorithm):
    result = _optimise(_structure(girder=True), SEMI, algorithm=algorithm)
    assert _ok_reasons(result) and all('Buckling' in reason for reason in _ok_reasons(result))


def test_the_weight_weld_study_shows_what_was_not_checked():
    from anystruct import optimize_window

    window = optimize_window.CreateOptimizeWindow.__new__(optimize_window.CreateOptimizeWindow)
    window._new_check_buckling_semi_analytical = types.SimpleNamespace(get=lambda: False)
    window._new_include_builtup_weld = types.SimpleNamespace(get=lambda: False)
    window._get_weld_metric_text = lambda: 'weld'
    window._get_weld_metric_unit = lambda: 'kg'
    window._get_weld_metric_for_optimization = lambda: 'weld_consumables'
    window._result_x_from_structure = lambda item: _x(item)
    structure = _optimise(_structure(girder=True), SEMI)[0]
    row = window._summarize_weight_weld_study_result(0.0, (structure,), 1.0)
    assert row['status'].startswith('OK, NOT checked') and 'Buckling' in row['status']
    assert any('prescriptive' in text for _, text in window._not_checked_rows(structure))


def test_the_optimiser_window_shows_what_was_not_checked(monkeypatch):
    shown = {}
    monkeypatch.setattr(solver_feedback, 'show_optimised_confidence',
                        lambda window, solver, panels, **place: shown.update(place))
    window = types.SimpleNamespace(
        _new_check_semi_analytical_buckling=types.SimpleNamespace(get=lambda: True),
        _opt_results={'line1': _optimise(_structure(girder=True), SEMI)},
        get_pressure_input=lambda line: {'lateral pressure': 0.0})
    multiple.CreateOptimizeMultipleWindow._show_confidence(window)
    assert 'Buckling NOT checked' in shown['not_checked']


def test_a_window_that_switches_the_girder_buckling_check_off_says_so(monkeypatch):
    from anystruct import optimize_window

    class Var:
        def __init__(self, value):
            self.value = value

        def get(self):
            return self.value

        def set(self, value):
            self.value = value

    messages = []
    for name in ('showinfo', 'showwarning', 'showerror'):
        monkeypatch.setattr(optimize_window.tk.messagebox, name,
                            lambda *args, **kwargs: messages.append(' '.join(args) + str(kwargs)))
    window = types.SimpleNamespace(_has_girder=True, _new_check_buckling_semi_analytical=Var(True),
                                   _new_check_buckling_ml_numeric=Var(False))
    optimize_window.CreateOptimizeWindow._ensure_single_buckling_check(window)
    assert window._new_check_buckling_semi_analytical.get() is False
    assert len(messages) == 1 and 'girder' in messages[0] and 'prescriptive' in messages[0]


@pytest.mark.parametrize('checks, warned', [(PRESCRIPTIVE, False), (SEMI, True)], ids=['prescriptive', 'semi'])
def test_harmonising_a_girder_line_warns_only_when_the_girder_was_not_checked(checks, warned):
    from tests.test_review_r2_20261228 import _multiple_window

    structure = _structure(girder=True)
    x = _x(structure)
    window = _multiple_window({'line1': structure}, {'line1': 0.0}, checks, 1.15,
                              {'line1': [structure, None, True, [(True, 'Check OK', x, [])]]})
    assert window.opt_harmonizer_historic()
    text = ' '.join(solver_feedback.not_checked_lines([('', window._opt_results['line1'][0])]))
    assert ('Buckling NOT checked' in text) is warned


# -- 3. two buckling methods at once --------------------------------------------------------------------------------
@pytest.mark.parametrize('algorithm', ['anysmart', 'scipy_de'])
def test_two_buckling_predictors_are_refused_before_the_search(algorithm, monkeypatch):
    monkeypatch.setattr(op, 'any_constraints_all', lambda *args, **kwargs: pytest.fail('searched'))
    checks = SEMI[:9] + (True,)
    with pytest.raises(ValueError, match='one of'):
        _optimise(_structure(), checks, algorithm=algorithm)


# -- 4. usage factors that are missing or not numbers ----------------------------------------------------------------
@pytest.mark.parametrize('bad', BAD)
@pytest.mark.parametrize('method', ['semi', 'numeric'])
def test_a_predictor_value_that_is_no_number_fails(bad, method):
    structure = _structure()
    checks = tuple(index == (7 if method == 'semi' else 9) for index in range(10))
    vector = [bad, bad, 1, 1.0] if method == 'semi' else [bad, bad, 1]
    result = op.any_constraints_all(_x(structure), structure, 0.0, float('inf'), chk=checks, ml_results=vector)
    assert result[0] is False
    assert result[3][8 if method == 'semi' else 10] in (0, math.inf)


@pytest.mark.parametrize('bad', BAD)
def test_the_design_yield_solve_does_not_hide_a_value_that_is_no_number(bad, monkeypatch):
    structure = _structure()
    monkeypatch.setattr(op, 'solver_has_design_yield', lambda solver: False)
    for first, second in ((bad, 0.1), (0.1, bad)):
        vectors = op._with_design_yield_usage([(structure, 50.0)], [[first, first, 1, 0.87]],
                                              lambda rows: [[second, second, 1, 1.0]])
        assert not np.any(vectors[0][:2] < 0.87)

    solver = types.SimpleNamespace(solve_anystructure_panel=lambda *args: {
        'valid_prediction': 1, 'buckling_usage_factor': bad, 'ultimate_usage_factor': bad})
    buckling, ultimate, refusal = design_usage_factors(solver, structure, 50.0, 1.15, 0.5, 0.5)
    assert buckling == ultimate == math.inf and refusal


@pytest.mark.parametrize('bad', [math.nan, -math.inf])
def test_the_numeric_predictors_give_infinity_for_no_number(bad):
    same = types.SimpleNamespace(transform=lambda rows: rows)
    valid = types.SimpleNamespace(predict=lambda rows: np.ones(len(rows)))
    regressor = types.SimpleNamespace(predict=lambda rows: np.full((len(rows), 2), bad))
    scaler = types.SimpleNamespace(inverse_transform=lambda values: values)
    models = {}
    for prefix in ('num SP int', 'num SP GLGT'):
        models.update({f'{prefix} validity predictor': valid, f'{prefix} validity xscaler': same,
                       f'{prefix} UF reg predictor': regressor, f'{prefix} UF reg xscaler': same,
                       f'{prefix} UF reg yscaler': scaler})
    assert list(op._predict_numeric_uf_group(models, [[0.0]], 'num SP int', 1.15)[0]) == [math.inf, math.inf, 1]

    window = types.SimpleNamespace(_get_selected_ml_algo=lambda: models, _get_selected_material_factor=lambda: 1.15,
                                   _get_ml_input_for_calc_object=lambda item, pressure: [0.0])
    row = multiple.CreateOptimizeMultipleWindow._predict_ml_numeric_for_to_run(
        window, [([_structure(), None], None, 0.0)])[0]
    assert list(row) == [math.inf, math.inf, 1]


@pytest.mark.parametrize('bad', BAD)
def test_the_main_window_colour_of_no_number_is_red(bad):
    from anystruct import main_application

    for method in ('_semi_analytical_uf_color', '_numeric_uf_color'):
        assert getattr(main_application.Application, method)(None, bad) == 'red'


@pytest.mark.parametrize('result', [{'Local buckling': {'Stiffener': [400.0, 90.0]}},
                                    {'Local buckling': 0, 'Plate': {'Plate buckling': 0.3}}, {}],
                         ids=['only-local', 'only-plate', 'empty'])
def test_an_incomplete_prescriptive_result_is_rejected_by_the_optimiser(result, monkeypatch):
    structure = _structure()
    monkeypatch.setattr(type(structure), 'plate_buckling', lambda self, optimizing=False: dict(result))
    checked = op.any_constraints_all(_x(structure), structure, 0.0, float('inf'), chk=PRESCRIPTIVE)
    assert checked[:2] == (False, 'Buckling') and checked[3][3] == math.inf


def _prescriptive(**groups):
    result = {'Plate': {'Plate buckling': 0.3},
              'Stiffener': {'Overpressure plate side': 0.3, 'Overpressure stiffener side': 0.3,
                            'Resistance between stiffeners': 0.3, 'Shear capacity': 0.3},
              'Girder': {'Overpressure plate side': 0, 'Overpressure girder side': 0, 'Shear capacity': 0},
              'Local buckling': {'Stiffener': [400.0, 90.0]}}
    result.update(groups)
    return {key: value for key, value in result.items() if value is not None}


@pytest.mark.parametrize('result', [
    _prescriptive(Plate=None), _prescriptive(**{'Local buckling': None, 'Plate': None}),
    {'Stiffener': {'Overpressure plate side': 0.3}},
    _prescriptive(Girder={'Overpressure plate side': 0.4}),
], ids=['no-plate', 'no-plate-no-local', 'one-entry', 'girder-incomplete'])
def test_the_fe_details_show_an_incomplete_prescriptive_result_as_failed(result):
    from anystruct import fe_plate_fields

    assert fe_plate_fields._selected_uf_from_buckling_result({'result': result}) == math.inf


@pytest.mark.parametrize('bad', BAD)
def test_the_fe_details_do_not_replace_a_missing_selected_usage_factor(bad):
    from anystruct import fe_plate_fields

    result = {'selected UF': bad, 'buckling UF': 0.2, 'plate lateral pressure UF': 0.4}
    assert fe_plate_fields._selected_uf_from_buckling_result({'result': result}) is None


# -- 5. harmonising with one candidate or one process ----------------------------------------------------------------
@pytest.mark.parametrize('processes, candidates', [(4, 1), (1, 2)])
def test_harmonising_without_need_for_processes_starts_none(processes, candidates, monkeypatch):
    from tests.test_review_r2_20261228 import _multiple_window

    monkeypatch.setattr(multiple, 'Pool', lambda *args, **kwargs: pytest.fail('a pool was started'))
    structure = _structure()
    rows = [(True, 'Check OK', _x(structure, 0.020 + 0.004 * number), []) for number in range(candidates)]
    window = _multiple_window({'line1': structure}, {'line1': 0.0}, NO_BUCKLING, 1.15,
                              {'line1': [structure, None, True, rows]})
    window._new_processes = types.SimpleNamespace(get=lambda: processes)
    assert window.opt_harmonizer_historic()


# -- 6. the PDF report ------------------------------------------------------------------------------------------------
def test_an_unbroken_word_is_broken_to_the_page_width():
    from reportlab.pdfbase.pdfmetrics import stringWidth
    from anystruct import report_generator as report

    for text in ('x' * 300, 'reason: ' + 'y' * 150 + ' end'):
        parts = report.wrapped_to_page(text)
        assert all(stringWidth(part, report._TEXT_FONT, report._TEXT_SIZE) <= report._TEXT_WIDTH for part in parts)
        assert ''.join(''.join(parts).split()) == ''.join(text.split())


def test_a_block_longer_than_a_page_continues_on_the_next_page():
    from reportlab.pdfgen.canvas import Canvas
    from anystruct import report_generator as report

    class Recording(Canvas):
        pages = 0

        def showPage(self):
            self.pages += 1
            super().showPage()

    writer = report.LetterMaker.__new__(report.LetterMaker)
    buffer = io.BytesIO()
    writer.c = Recording(buffer, pageCompression=0)
    textobject = writer._begin_text(400)
    textobject.setFillColor('darkorange')
    heights = []
    for number in range(100):
        textobject.textLine(f'line number {number};')
        heights.append(textobject.getY())
    writer.c.drawText(textobject)
    writer.c.save()
    assert min(heights) >= 0 and writer.c.pages >= 2 and textobject.continued
    data = buffer.getvalue()
    assert all(data.count(f'(line number {number};)'.encode()) == 1 for number in range(100))


# -- 1. the optimiser windows (real windows) --------------------------------------------------------------------------
@pytest.fixture
def application(monkeypatch):
    tk = pytest.importorskip('tkinter')
    from anystruct import main_application

    monkeypatch.setattr(main_application.Application, '_prompt_startup_calculation_mode', lambda self: None)
    # The redraw that a window resize starts 150 ms later restores the selected line's entries, among them the
    # material factor set below. It comes when the desktop sends a resize, so it must not reach these tests.
    monkeypatch.setattr(main_application.Application, '_finish_resize', lambda self: None)
    for name in ('showinfo', 'showerror', 'showwarning'):
        monkeypatch.setattr(tk.messagebox, name, lambda *args, **kwargs: None)
    root = tk.Tk()
    root.withdraw()
    try:
        app = main_application.Application(root)
        app.open_example()
        app._new_material_factor.set(1.1)  # not the factor of the lines
        yield tk, app
    finally:
        root.destroy()


def _model(app):
    return _state(app._line_to_struc)


def _set_bounds(window, plate_thk):
    for name, value in (('spacing', 700), ('pl_thk', plate_thk), ('web_h', 400), ('web_thk', 12), ('fl_w', 150),
                        ('fl_thk', 20)):
        for end in ('upper', 'lower'):
            getattr(window, f'_new_{name}_{end}').set(value)
    window._new_processes.set(1)


def _no_buckling(window):
    for name in ('sec_mod', 'min_pl_thk', 'shear_area', 'buckling', 'fatigue', 'slamming', 'local_buckling'):
        getattr(window, f'_new_check_{name}').set(False)


@pytest.mark.gui
def test_the_single_optimiser_window_does_not_change_the_model(application):
    from anystruct import optimize_window

    tk, app = application
    app._active_line, app._line_is_active = 'line3', True
    before = _model(app)
    window = optimize_window.CreateOptimizeWindow(tk.Toplevel(app._parent), app)
    _no_buckling(window)
    window._new_span.set(window._new_span.get() + 0.5)
    for outcome, plate_thk in (('refused', 20), ('failed', 1), ('successful', 24)):
        _set_bounds(window, plate_thk)
        window._new_check_min_pl_thk.set(outcome == 'failed')
        window._new_algorithm.set('random' if outcome == 'refused' else 'anysmart')
        if outcome == 'refused':
            with pytest.raises(ValueError):
                window.run_optimizaion()
        else:
            window.run_optimizaion()
            assert (window._opt_results[0] is not None) is (outcome == 'successful')
        assert _model(app) == before, outcome
    window._frame.destroy()


@pytest.mark.gui
def test_the_multiple_optimiser_window_does_not_change_the_model(application):
    from anystruct import optimize_multiple_window

    tk, app = application
    app._multiselect_lines = ['line3']
    before = _model(app)
    window = optimize_multiple_window.CreateOptimizeMultipleWindow(tk.Toplevel(app._parent), app)
    window._active_lines = ['line3']
    _no_buckling(window)
    for outcome, plate_thk in (('refused', 20), ('failed', 1), ('successful', 24)):
        _set_bounds(window, plate_thk)
        window._new_check_min_pl_thk.set(outcome == 'failed')
        window._new_harmonizer.set(outcome == 'successful')
        window._new_algorithm.set('random' if outcome == 'refused' else 'anysmart')
        if outcome == 'refused':
            with pytest.raises(ValueError):
                window.run_optimizaion()
        else:
            window.run_optimizaion()
            assert (window._opt_results['line3'][0] is not None) is (outcome == 'successful')
            if outcome == 'successful':
                chosen = window._opt_results['line3'][0]
                assert chosen.Plate.mat_factor == 1.1
        assert _model(app) == before, outcome
    window._frame.destroy()


@pytest.mark.gui
def test_the_cylinder_optimiser_window_works_on_copies(application):
    from anystruct import line_structure, optimize_cylinder

    tk, app = application
    cylinder = calc.CylinderAndCurvedPlate(main_dict=ex.shell_main_dict, shell=calc.Shell(ex.shell_dict),
                                           long_stf=calc.Structure(ex.obj_dict_cyl_long2))
    app._line_to_struc['line3'][5] = cylinder
    app._active_line, app._line_is_active = 'line3', True
    before = _model(app)
    window = optimize_cylinder.CreateOptimizeCylinderWindow(tk.Toplevel(app._parent), app)
    bundle = app._line_to_struc['line3']
    assert window._initial_cylinder_obj is not line_structure.cylinder(bundle)
    assert window._initial_calc_obj is not line_structure.structure(bundle)
    window._new_design_pressure.set(0.123)
    window._new_sasd.set(12.0)
    window._prepare_cylinder_for_optimization()
    assert _model(app) == before
    window._frame.destroy()


@pytest.mark.gui
def test_the_span_optimiser_window_does_not_change_the_model(application, monkeypatch, tmp_path):
    from anystruct import optimize_geometry

    tk, app = application
    before = _model(app)
    window = optimize_geometry.CreateOptGeoWindow(tk.Toplevel(app._parent), app)
    window._show_weight_figure = lambda *args: None
    window._active_points = ['point1', 'point4', 'point8', 'point5']
    _no_buckling(window)
    window._new_check_shear_area.set(True)
    _set_bounds(window, 24)
    window._new_opt_span_min.set(3)
    window._new_opt_span_max.set(4)
    monkeypatch.chdir(tmp_path)  # saving also writes geo_opt_2.pickle here
    saved = tmp_path / 'span.txt'
    monkeypatch.setattr(optimize_geometry.filedialog, 'asksaveasfile', lambda **kwargs: open(saved, 'w'))
    window.run_optimizaion(save_results=True)
    assert _model(app) == before
    assert 'Shear area NOT checked' not in saved.read_text()  # the check runs now
    assert 'Shear area NOT checked' not in window._confidence_label.cget('text')
    window._frame.destroy()
