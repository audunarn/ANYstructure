"""Fixes from the review of the solver update."""
import copy
import inspect
import types

import pytest

from anystruct import calc_structure as calc
from anystruct import example_data as ex
from anystruct import report_generator, solver_feedback

SNIPED_UF = 1.045669


def _buckling(**local):
    return {'Plate': {'Plate buckling': 0.5},
            'Stiffener': {'Overpressure plate side': 0.95, 'Overpressure stiffener side': 0.3,
                          'Resistance between stiffeners': 0.2, 'Shear capacity': 0.1},
            'Girder': {'Overpressure plate side': 0, 'Overpressure girder side': 0, 'Shear capacity': 0},
            'Local buckling': dict({'Stiffener': [400.0, 90.0], 'Girder': [500.0, 100.0],
                                    'Torsional buckling beta': '1.0'}, **local)}


# -- 1. the governing prescriptive usage factor ---------------------------------------------------------------------
def test_the_sniped_end_plate_check_governs_when_it_is_largest():
    buckling = _buckling(**{'Sniped end plate yield': SNIPED_UF})
    assert report_generator.highest_buckling_utilization(buckling) == SNIPED_UF
    assert report_generator.highest_buckling_utilization(_buckling()) == 0.95


@pytest.mark.parametrize('group', ['Plate', 'Local buckling', 'Something new'])
def test_an_unknown_numeric_entry_is_not_left_out_silently(group):
    buckling = _buckling()
    buckling.setdefault(group, {})['A new check'] = 1.7
    with pytest.raises(ValueError, match='A new check'):
        solver_feedback.prescriptive_usage_factors(buckling)


def test_without_usage_factors_there_is_no_highest_one():
    assert report_generator.highest_buckling_utilization({'Local buckling': _buckling()['Local buckling']}) is None


def test_fe_panel_usage_factor_includes_the_sniped_end():
    from anystruct import fe_plate_fields

    item = {'result': _buckling(**{'Sniped end plate yield': SNIPED_UF})}
    assert fe_plate_fields._selected_uf_from_buckling_result(item) == SNIPED_UF


def _sniped_structure():
    values = dict(ex.obj_dict, **{'puls stiffener end': ['Continuous', ''], 'stiffener end support': ['Sniped', '']})
    main_dict = dict(ex.prescriptive_main_dict, **{'stiffener end support': ['Sniped', '']})
    return calc.AllStructure(Plate=calc.CalcScantlings(values), Stiffener=calc.CalcScantlings(values), Girder=None,
                             main_dict=main_dict)


def test_the_optimiser_applies_the_sniped_end_check(monkeypatch):
    from anystruct import optimize as op

    structure = _sniped_structure()
    real = type(structure).plate_buckling

    def fails_at_the_sniped_end(self, optimizing=False):
        result = _buckling() if optimizing else _buckling(**{'Sniped end plate yield': SNIPED_UF})
        return result

    monkeypatch.setattr(type(structure), 'plate_buckling', fails_at_the_sniped_end)
    x = [structure.Plate.spacing / 1000 if structure.Plate.spacing > 10 else structure.Plate.spacing, 0.018, 0.4,
         0.012, 0.15, 0.02, structure.Plate.span, structure.Plate.girder_lg]
    checks = (False, False, False, True, False, False, False, False, False, False)
    result = op.any_constraints_all(x, structure, 0.0, float('inf'), chk=checks)
    assert result[:2] == (False, 'Buckling') and result[3][3] == SNIPED_UF


# -- 2. the solve with fy / gamma_M ---------------------------------------------------------------------------------
@pytest.mark.parametrize('material_factor', [0.8, 1.0, 1.15])
def test_the_optimiser_applies_the_design_yield_at_every_material_factor(material_factor):
    from anystruct import optimize as op
    from anystruct.api import FlatStru
    from anystruct.semianalytical_design import with_design_yield

    panel = FlatStru('Flat plate, stiffened')
    panel.set_material(355, 210000, material_factor, 0.3)
    panel.set_plate_geometry(750, 18, 4000)
    panel.set_stresses(pressure=0, sigma_x1=144, sigma_x2=144, sigma_y1=108, sigma_y2=108, tau_xy=36)
    panel.set_stiffener(hw=250, tw=12, bf=100, tf=15)
    panel.set_fixation_parameters()
    panel.set_puls_parameters(sp_or_up='SP', puls_boundary='Int')
    structure = panel._FlatStructure
    acceptance = 1 / material_factor
    pressure = 20.0
    nominal = op._solve_semi_analytical_uf([structure, None], pressure, acceptance)
    expected = list(nominal[:2])
    if material_factor != 1 and min(expected) < acceptance:
        reduced = op._solve_semi_analytical_uf([with_design_yield(structure, material_factor), None], pressure, 1.0)
        expected = [max(a, b * acceptance) for a, b in zip(expected, reduced[:2])]
    single = op._predict_semi_analytical_uf([structure, None], pressure, default_acceptance=acceptance)
    batch = op._predict_semi_analytical_uf_batch([([structure, None], None, pressure)], acceptance)[0]
    assert single[:2] == pytest.approx(expected, rel=1e-6)
    assert batch[:2] == pytest.approx(expected, rel=1e-6)


# -- 3. the confidence is that of the solve which gave the usage factor ---------------------------------------------
def test_the_confidence_check_sees_the_input_of_the_optimiser(monkeypatch):
    import numpy as np
    from anybuckling.semianalytical import solver as solver_module
    from anystruct import optimize as op
    from anystruct import optimize_window

    values = dict(ex.obj_dict, **{'puls stiffener end': ['Continuous', '']})
    structure = calc.AllStructure(Plate=calc.CalcScantlings(values), Stiffener=calc.CalcScantlings(values),
                                  Girder=None, main_dict=ex.prescriptive_main_dict)
    seen = []
    real = solver_module.anystructure_panel_inputs

    def spy(calc_object, lat_press=0.0, *args, **kwargs):
        inputs = real(calc_object, lat_press, *args, **kwargs)
        seen.extend((round(panel.pressure, 9), round(panel.plate_thickness, 6), round(panel.stiffener_height, 6))
                    for _, panel in inputs or [])
        return inputs

    monkeypatch.setattr(solver_module, 'anystructure_panel_inputs', spy)
    span, lg = structure.Plate.span, structure.Plate.girder_lg
    lower = np.array([0.7, 0.012, 0.25, 0.010, 0.10, 0.012, span, lg])
    upper = np.array([0.7, 0.024, 0.40, 0.012, 0.15, 0.016, span, lg])
    chosen = op.run_optmizataion(structure, lower, upper, 0.12, np.array([0.05, 0.004, 0.05, 0.002, 0.05, 0.004]),
                                 const_chk=(True, True, True, False, False, False, False, True, False, False),
                                 processes=1, use_weight_filter=False, material_factor=1.15)[0]
    assert chosen is not None
    optimiser = set(seen)
    seen.clear()
    stub = types.SimpleNamespace(
        _frame=None, _result_label=None, _opt_results=(chosen,), _new_design_pressure=types.SimpleNamespace(get=lambda: 0.12),
        _new_check_buckling_semi_analytical=types.SimpleNamespace(get=lambda: True))
    monkeypatch.setattr(solver_feedback, 'show_optimised_confidence',
                        lambda window, solver, panels, **place: solver_feedback.optimised_panels_text(solver, panels))
    optimize_window.CreateOptimizeWindow._show_confidence(stub)
    assert seen and set(seen) <= optimiser


# -- 4. every usage factor shows its low confidence ------------------------------------------------------------------
def test_one_helper_marks_a_low_confidence_usage_factor():
    assert solver_feedback.marked_uf('UF 0.35', '#71aacf', True, uf=0.35, separator='\n') == \
        ('UF 0.35\nLOW CONFIDENCE', 'orange')
    assert solver_feedback.marked_uf('UF 1.35', 'red', True, uf=1.35) == ('UF 1.35 LOW CONFIDENCE', 'red')
    assert solver_feedback.marked_uf('UF=0.3', 'green', True) == ('UF=0.3 LOW CONFIDENCE', 'orange')
    assert solver_feedback.marked_uf('UF 0.35', '#71aacf', False, uf=0.35) == ('UF 0.35', '#71aacf')


def _fe_panel(low):
    from anystruct import fe_plate_fields

    return fe_plate_fields.FeaBucklingPanel(
        field_id='field_1', field=None, stress=None, anystructure_input={}, plot_bounds=(0, 1, 0, 1),
        buckling_result={'result': {'confidence': 'low' if low else 'high'}}, usage_factor=0.35)


def test_fe_canvas_and_labels_mark_low_confidence():
    from anystruct import main_application

    app = types.SimpleNamespace(_fea_color_code=types.SimpleNamespace(get=lambda: True),
                                _fea_uf_color_limits=lambda: (0.0, 1.0))
    colour = main_application.Application._fea_panel_canvas_color
    assert colour(app, _fe_panel(True), 0) == 'orange' and colour(app, _fe_panel(False), 0) != 'orange'
    assert main_application.fea_panel_uf_text(_fe_panel(True), 'UF 0.35', '\n') == 'UF 0.35\nLOW CONFIDENCE'
    assert main_application.fea_panel_uf_text(_fe_panel(False), 'UF 0.35', '\n') == 'UF 0.35'
    for method in ('_populate_fea_buckling_tk3d_canvas', '_draw_fea_buckling_canvas'):
        assert 'fea_panel_uf_text' in inspect.getsource(getattr(main_application.Application, method))


def test_cost_study_and_weight_weld_study_mark_low_confidence(monkeypatch):
    from anystruct import optimize_window
    from anystruct.api import FlatStru

    panel = FlatStru('Flat plate, stiffened')
    panel.set_material(355, 210000, 1.15, 0.3)
    panel.set_plate_geometry(800, 18, 400)  # wider than long: low confidence
    panel.set_stresses(pressure=0, sigma_x1=80, sigma_x2=80, sigma_y1=60, sigma_y2=60, tau_xy=20)
    panel.set_stiffener(hw=250, tw=12, bf=100, tf=15)
    panel.set_fixation_parameters()
    panel.set_puls_parameters(sp_or_up='SP', puls_boundary='Int')
    structure = panel._FlatStructure
    window = optimize_window.CreateOptimizeWindow.__new__(optimize_window.CreateOptimizeWindow)
    window._new_check_buckling_semi_analytical = types.SimpleNamespace(get=lambda: True)
    window._new_design_pressure = types.SimpleNamespace(get=lambda: 0.01)
    window._new_include_builtup_weld = types.SimpleNamespace(get=lambda: False)
    window._get_weld_metric_for_optimization = lambda: 'weld_consumables'
    window._get_weld_metric_text = lambda: 'weld consumables'
    window._get_weld_metric_unit = lambda: 'kg'
    window._result_x_from_structure = lambda obj: [0.8, 0.018, 0.25, 0.012, 0.1, 0.015, 0.4, 10]
    window._stiffener_type_from_structure = lambda obj: 'T'
    row = window._summarize_weight_weld_study_result(0.0, (structure,), 1.0)
    assert row['status'] == 'OK, LOW CONFIDENCE'
    assert window._confidence_row(structure)[0] == 'Buckling confidence'
    assert 'MUCH HIGHER' in window._confidence_row(structure)[1]
    _show_in_a_stub_window(window, structure, monkeypatch)


def _show_in_a_stub_window(window, structure, monkeypatch):
    """The confidence shown by the window after an optimisation, without a display."""
    import tkinter

    texts = []

    class Label:
        def __init__(self, *args, **kwargs):
            pass

        def config(self, text):
            texts.append(text)

        def place(self, **kwargs):
            pass

        def place_forget(self):
            pass

        def lift(self):
            pass

    monkeypatch.setattr(tkinter, 'Label', Label)
    monkeypatch.setattr(solver_feedback, 'run_in_background', lambda widget, work, done: done(work()))
    # The real renderer of the cost study, so that a lost call of the warning or of the report row is seen.
    ignored = types.SimpleNamespace(config=lambda **kwargs: None, update=lambda: None, set=lambda value: None,
                                    get=lambda: 'anysmart')
    for name in ('_result_label', '_opt_actual_running_time', '_new_opt_spacing', '_new_opt_pl_thk',
                 '_new_opt_web_h', '_new_opt_web_thk', '_new_opt_fl_w', '_new_opt_fl_thk', '_new_algorithm',
                 '_new_pressure_side', '_new_slamming_pressure', '_new_span'):
        setattr(window, name, ignored)
    window.draw_properties = lambda: None
    window.get_running_time = lambda: (1, 1)
    window._get_optimizer_count_label = lambda: 'Candidates'
    window._get_weld_bias_for_optimization = lambda: 0.0
    reports = []
    window._show_cost_study_report = reports.append
    window._frame = None
    window._opt_results = (structure,)
    window._show_cost_study_result({'steel': 1.0, 'weld': 1.0}, 0.0)
    assert texts and 'MUCH HIGHER' in texts[-1]
    assert 'MUCH HIGHER' in dict(reports[0]['summary'])['Buckling confidence']


# -- 7. the worker thread --------------------------------------------------------------------------------------------
def test_a_worker_that_exits_gives_a_message_in_the_window():
    class Widget:
        def __init__(self):
            self.calls = []

        def after(self, ms, function):
            self.calls.append(function)

    def work():
        raise SystemExit('worker exit')

    widget, shown = Widget(), []
    solver_feedback.run_in_background(widget, work, shown.append).join(30)
    widget.calls.pop()()
    assert shown and 'could not be checked' in shown[0] and 'worker exit' in shown[0]


@pytest.mark.parametrize('where', ['api', 'optimised panel'])
def test_low_confidence_of_only_the_design_yield_solve_is_shown(where, monkeypatch):
    from anybuckling.semianalytical import solver as solver_module
    from anystruct import optimize as op
    from anystruct.api import FlatStru

    real = solver_module.solve_anystructure_panel

    def low_at_the_design_yield(structure, *args, **kwargs):
        solved = dict(real(structure, *args, **kwargs))
        solved['confidence'] = 'low' if structure.Plate.mat_factor == 1 else 'high'
        solved['confidence_reasons'] = ['design-yield-only'] if solved['confidence'] == 'low' else []
        return solved

    panel = FlatStru('Flat plate, stiffened')
    panel.set_material(355, 210000, 1.15, 0.3)
    panel.set_plate_geometry(750, 18, 4000)
    panel.set_stresses(pressure=0.05, sigma_x1=80, sigma_x2=80, sigma_y1=60, sigma_y2=60, tau_xy=20)
    panel.set_stiffener(hw=250, tw=12, bf=100, tf=15)
    panel.set_fixation_parameters()
    panel.set_puls_parameters(sp_or_up='SP', puls_boundary='Int')
    panel.set_buckling_parameters(calculation_method='SemiAnalytical S3/U3', buckling_acceptance='ultimate')
    monkeypatch.setattr(op.semi_analytical, 'solve_anystructure_panel', low_at_the_design_yield)
    if where == 'api':
        result = panel.get_buckling_results()
        assert result['confidence'] == 'low' and result['confidence_reasons'] == ['design-yield-only']
    else:
        low, reasons = solver_feedback.panel_low_confidence(op.semi_analytical, panel._FlatStructure, 50.0)
        assert low and reasons == ['design-yield-only']


# -- 6 is in test_harmonise_20261228.py -------------------------------------------------------------------------------
# -- 5. warnings in the PDF report -----------------------------------------------------------------------------------
@pytest.mark.gui
def test_pdf_warnings_do_not_overlap_the_next_panel(monkeypatch, tmp_path):
    tk = pytest.importorskip('tkinter')
    from reportlab.pdfgen.textobject import PDFTextObject
    from anystruct import main_application

    monkeypatch.setattr(main_application.Application, '_prompt_startup_calculation_mode', lambda self: None)
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip('no display')
    root.withdraw()
    try:
        app = main_application.Application(root)
        app.open_example()
        names = sorted(app._line_dict)
        pair = next((a, b) for a, b in zip(names, names[1:])
                    if all(app._line_to_struc.get(n, [None])[0] is not None and
                           app._line_to_struc[n][0].Stiffener is not None for n in (a, b)))
        app._new_buckling_method.set('SemiAnalytical S3/U3')
        for name in pair:
            app._active_line, app._line_is_active = name, True
            app.set_selected_variables(name)
            app._new_field_len.set(450)
            app._new_stf_spacing.set(800)
            app.new_structure()
        app.update_frame()
        drawn = []
        real = PDFTextObject.textLine

        def record(self, text=''):
            drawn.append((self._canvas.getPageNumber(), round(self.getX()), self.getY(), text))
            return real(self, text)

        monkeypatch.setattr(PDFTextObject, 'textLine', record)
        monkeypatch.chdir(tmp_path)
        monkeypatch.setattr(main_application.filedialog, 'asksaveasfilename', lambda **kwargs: str(tmp_path / 'r.pdf'))
        app.report_generate()
        assert sum('MUCH HIGHER' in text for *_, text in drawn) >= 2
        results = [item for item in drawn if item[1] == 30]
        clashes = [(a, b) for i, a in enumerate(results) for b in results[i + 1:]
                   if a[0] == b[0] and abs(a[2] - b[2]) < 10]
        assert not clashes, clashes[:2]
        assert min(item[2] for item in results) >= 10, 'text below the page'
    finally:
        root.destroy()
