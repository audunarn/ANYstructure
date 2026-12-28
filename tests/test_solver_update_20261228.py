"""ANYstructure with the corrected ANYbuckling solver: pinned revision, torsional beta and low confidence."""
import copy
import importlib
import time
import types
from pathlib import Path

import numpy as np
import pytest

from anystruct.api import FlatStru

ROOT = Path(__file__).resolve().parents[1]
CORRECTED = '9014a90248524fc21a19972f43b1061153030f41'
STOCKY = 'eq. 7.35 (stocky plates)'
BETA_KEY = 'torsional buckling beta'
WIDER = 'downgrade:stiffened-panel-wider-than-long:first-yield-may-be-far-unconservative'


def _feedback():
    return importlib.import_module('anystruct.solver_feedback')


def _flat(span=4000, spacing=750, pressure=0.0, method='SemiAnalytical S3/U3', **buckling):
    panel = FlatStru('Flat plate, stiffened')
    panel.set_material(355, 210000, 1.15, 0.3)
    panel.set_plate_geometry(spacing, 18, span)
    panel.set_stresses(pressure=pressure, sigma_x1=80, sigma_x2=80, sigma_y1=60, sigma_y2=60, tau_xy=20)
    panel.set_stiffener(hw=250, tw=12, bf=100, tf=15)
    panel.set_fixation_parameters()
    panel.set_puls_parameters(sp_or_up='SP', puls_boundary='Int')
    panel.set_buckling_parameters(calculation_method=method, buckling_acceptance='ultimate', **buckling)
    return panel


def _wide(pressure=0.0):
    """Span 400 mm, stiffener spacing 800 mm: length / spacing 0.5."""
    return _flat(span=400, spacing=800, pressure=pressure)


def test_the_corrected_anybuckling_revision_is_pinned():
    workflow = (ROOT / '.github' / 'workflows' / 'tests.yml').read_text(encoding='utf-8')
    assert workflow.count('ref: ' + CORRECTED) == 2
    assert 'a47847adccd5232e8b15a8f875f7b3ea26100a29' not in workflow


# -- low confidence -------------------------------------------------------------------------------------------------
def test_api_keeps_the_reasons_and_leaves_the_usage_factors_alone():
    import anybuckling.api as source

    panel = _wide()
    result = panel.get_buckling_results()
    plain = source.FlatStru._semi_analytical_buckling_results(panel)
    assert result['confidence'] == 'low'
    assert any(reason.endswith(WIDER[len('downgrade:'):]) for reason in result['confidence_reasons'])
    for key in ('buckling UF', 'ultimate UF', 'valid prediction', 'selected UF'):
        assert result[key] == plain[key]


def test_api_with_pressure_counts_the_solve_with_the_design_yield():
    result = _wide(pressure=0.05).get_buckling_results()
    assert result['confidence'] == 'low' and result['confidence_reasons']


def test_medium_confidence_is_not_a_warning():
    feedback = _feedback()
    result = _flat().get_buckling_results()
    assert result['confidence'] != 'low'
    assert result['confidence_reasons'] == []
    assert feedback.confidence_lines(False, ['mode-convergence:not-run']) == []
    assert feedback.shown_color('green', False) == 'green'


def test_wider_than_long_is_stated_first_and_unknown_reasons_are_kept():
    lines = _feedback().confidence_lines(True, ['single:something-new', 'mode-convergence:max-drift=0.2', WIDER])
    assert lines[0].startswith('LOW CONFIDENCE')
    assert 'wider than long' in lines[1] and 'MUCH HIGHER' in lines[1]
    for figure in ('1 % at length/spacing 0.5', '3 to 6 % at 0.4', '10 to 32 % at 0.2'):
        assert figure in lines[1]
    assert '- single:something-new' in lines
    assert any('20 %' in line for line in lines)


def test_low_confidence_changes_no_colour_that_decides():
    feedback = _feedback()
    assert feedback.shown_color('green', True) == 'orange'
    assert feedback.shown_color('red', True) == 'red'


def test_design_usage_factors_returns_the_solve_with_the_design_yield():
    from anystruct import optimize as op
    from anystruct.semianalytical_design import design_usage_factors

    structure = _wide(pressure=0.05)._FlatStructure
    solves = []
    expected = design_usage_factors(op.semi_analytical, structure, 50.0, 1.15, 0.5, 0.6)
    assert design_usage_factors(op.semi_analytical, structure, 50.0, 1.15, 0.5, 0.6, solves=solves) == expected
    assert [solved['confidence'] for solved in solves] == ['low']


def test_optimised_panel_wider_than_long_is_reported():
    from anystruct import optimize as op

    feedback = _feedback()
    structure = _wide()._FlatStructure
    text = feedback.optimised_panels_text(op.semi_analytical, [('line3: ', structure, 10.0)])
    assert 'line3: LOW CONFIDENCE' in text and 'MUCH HIGHER' in text
    assert feedback.optimised_panels_text(op.semi_analytical, [('', _flat()._FlatStructure, 0.0)]) == ''
    assert 'not checked' in feedback.optimised_panels_text(op.semi_analytical, [('', structure, None)])


def test_report_lines_and_highest_prescriptive_utilization():
    from anystruct import report_generator as report

    buckling = _flat(method='DNV-RP-C201 - prescriptive')._FlatStructure.plate_buckling()
    values = [buckling['Plate']['Plate buckling']] + [
        value for part in ('Stiffener', 'Girder') for value in buckling[part].values()]
    assert report.highest_buckling_utilization(buckling) == max(values)
    low = {'low confidence': True, 'confidence_reasons': [WIDER]}
    assert any('MUCH HIGHER' in line for line in report.semi_analytical_warning_lines(low))
    assert report.semi_analytical_warning_lines({'confidence': 'medium'}) == []


def test_fe_panel_details_show_low_confidence():
    from anystruct import fe_plate_fields

    result = _wide().get_buckling_results()
    panel = types.SimpleNamespace(field_id='F1', usage_factor=result['selected UF'], anystructure_input={},
                                  buckling_result={'result': result})
    text = fe_plate_fields.format_panel_buckling_details(panel)
    assert 'LOW CONFIDENCE' in text and 'MUCH HIGHER' in text


def test_fe_session_names_the_low_confidence_panels():
    from anystruct import fe_plate_fields

    panels = tuple(types.SimpleNamespace(field_id=name, buckling_result={'result': panel.get_buckling_results()})
                   for name, panel in (('F1', _wide()), ('F2', _flat())))
    session = fe_plate_fields.FeaBucklingSession(inp_path='', frd_path=None, model=None, fields=(), panels=panels)
    assert len(session.diagnostics) == 1
    assert '1 panel(s)' in session.diagnostics[0] and session.diagnostics[0].endswith('F1')


def test_the_refinement_check_that_never_runs_is_not_given_as_a_reason():
    feedback = _feedback()
    reasons = ['single:mode-convergence:not-run', 'mode-convergence:not-run', 'continuation-lost-stability',
               'something-new']
    assert feedback.plain_reasons(reasons) == ['The load path lost stability during the calculation.', 'something-new']
    assert not any('finer solution basis' in line for line in feedback.confidence_lines(True, reasons))


# -- the second solve with fy / gamma_M in the optimiser ------------------------------------------------------------
def test_optimiser_does_not_repeat_the_design_yield_solve(monkeypatch):
    from anystruct import optimize as op

    calls = []
    real = op._solve_semi_analytical_uf

    def counting(*args, **kwargs):
        calls.append(args)
        return real(*args, **kwargs)

    structure = _flat(pressure=0.02)._FlatStructure
    once = real([structure, None], 20.0, 0.87, None, None)
    assert once[2] == 1 and min(once[0:2]) < once[3], 'the old code would have solved this candidate twice'
    monkeypatch.setattr(op, '_solve_semi_analytical_uf', counting)
    assert np.array_equal(op._predict_semi_analytical_uf([structure, None], 20.0), once)
    assert len(calls) == 1


# -- torsional beta -------------------------------------------------------------------------------------------------
def _build(buckling_values=None):
    from anystruct import project_services

    base = dict.fromkeys(
        'material material_factor span spacing plate_thk stf_web_h stf_web_t stf_fl_w stf_fl_t structure_type '
        'stf_type sigma_y1 sigma_y2 sigma_x1 sigma_x2 tau_xy plate_kpp stf_kps stf_km1 stf_km2 stf_km3 '
        'pressure_side zstar_optimization puls_method puls_boundary puls_stiffener_end puls_sp_or_up '
        'puls_up_boundary panel_or_shell girder_lg'.split(), 1)
    buckling = dict.fromkeys(
        'min_pressure_adjacent_spans load_factor_stresses stiffener_end_support girder_end_support tension_field '
        'plate_effective_against_sigy buckling_length_factor_stf buckling_length_factor_girder km3 km2 '
        'girder_dist_lateral_support stiffener_dist_lateral_support panel_length fabrication_method_stiffener '
        'fabrication_method_girder'.split(), 1)
    buckling.update(buckling_values or {})
    return project_services.FlatStructurePropertyService.build(project_services.FlatStructurePropertyRequest(
        calculation_domain='Flat plate, stiffened', base_values=base,
        girder_values=dict(web_h=1, web_t=1, fl_w=1, fl_t=1, type='T'), buckling_values=buckling,
        structure_types={}))[0]


def test_built_properties_carry_the_beta_choice():
    assert _build({'torsional_buckling_beta': STOCKY})['main dict'][BETA_KEY] == [STOCKY, '']
    assert _build()['main dict'][BETA_KEY] == ['1.0', '']


def test_harmonised_panel_keeps_its_own_beta():
    feedback = _feedback()
    shared = {BETA_KEY: [STOCKY, ''], 'km3': [12, '']}
    assert feedback.with_own_beta(shared, {BETA_KEY: ['1.0', '']}) == {BETA_KEY: ['1.0', ''], 'km3': [12, '']}
    assert feedback.with_own_beta(shared, {})[BETA_KEY] == ['1.0', '']


def test_api_refuses_a_choice_the_installed_solver_cannot_apply(monkeypatch):
    feedback = _feedback()
    panel = _flat(method='DNV-RP-C201 - prescriptive')
    monkeypatch.setattr(feedback, 'BETA_SUPPORTED', False)
    with pytest.raises(ValueError, match='newer ANYbuckling'):
        panel.set_buckling_parameters(torsional_buckling_beta='1.0')


def _tk_root(tk):
    """A Tk root; on Windows a new one occasionally fails just after another was destroyed."""
    for attempt in range(5):
        try:
            return tk.Tk()
        except tk.TclError:
            if attempt == 4:
                pytest.skip('no display')
            time.sleep(0.5)


# -- main window ----------------------------------------------------------------------------------------------------
@pytest.fixture
def app(monkeypatch):
    tk = pytest.importorskip('tkinter')
    from anystruct import main_application

    root = _tk_root(tk)
    root.withdraw()
    monkeypatch.setattr(main_application.Application, '_prompt_startup_calculation_mode', lambda self: None)
    application = main_application.Application(root)
    application.open_example()
    keep = 'line3'
    application._line_to_struc = {keep: application._line_to_struc[keep]}
    application._active_line, application._line_is_active = keep, True
    yield application
    root.destroy()


def _main(app):
    return app._line_to_struc[app._active_line][0].get_main_properties()['main dict']


@pytest.mark.gui
def test_old_project_gets_beta_one_and_the_choice_survives_a_manual_edit(app):
    app.set_selected_variables(app._active_line)
    assert _main(app)[BETA_KEY][0] == '1.0'
    assert app._new_buckling_torsional_beta.get() == '1.0'

    app._new_buckling_torsional_beta.set(STOCKY)
    app.new_structure()
    assert _main(app)[BETA_KEY][0] == STOCKY

    app._new_buckling_torsional_beta.set('1.0')
    app.set_selected_variables(app._active_line)
    assert app._new_buckling_torsional_beta.get() == STOCKY
    app._new_plate_thk.set(app._new_plate_thk.get() + 1)
    app.new_structure()
    assert _main(app)[BETA_KEY][0] == STOCKY


@pytest.mark.gui
def test_beta_choice_is_saved_and_loaded_with_the_project(app, tmp_path):
    app.set_selected_variables(app._active_line)
    app._new_buckling_torsional_beta.set(STOCKY)
    app.new_structure()
    target = tmp_path / 'project.txt'
    app.savefile(filename=str(target))
    app._new_buckling_torsional_beta.set('1.0')
    app.openfile(defined=str(target))
    assert app._line_to_struc['line3'][0].get_main_properties()['main dict'][BETA_KEY][0] == STOCKY


def _canvas_text(canvas):
    return '\n'.join(str(canvas.itemcget(item, 'text')) for item in canvas.find_all() if canvas.type(item) == 'text')


@pytest.mark.gui
def test_main_window_shows_which_beta_was_used(app):
    app._new_buckling_method.set('DNV-RP-C201 - prescriptive')
    app.set_selected_variables(app._active_line)
    app.update_frame()
    assert 'torsional beta used: 1.0' in _canvas_text(app._result_canvas)


@pytest.mark.gui
def test_main_window_line_wider_than_long(app):
    from anystruct import optimize as op

    app.set_selected_variables(app._active_line)
    app._new_field_len.set(450)  # ANYbuckling's RP-C201 check divides by zero at span = spacing / 2
    app._new_stf_spacing.set(800)
    app._new_buckling_method.set('SemiAnalytical S3/U3')
    app.new_structure()
    state = app.get_color_and_calc_state()
    result = state['SemiAnalytical']['line3']
    structure = app._line_to_struc['line3'][0]
    pressure = app.get_highest_pressure('line3')['normal'] / 1000
    nominal = op.semi_analytical.solve_anystructure_panel(copy.deepcopy(structure), pressure)
    assert result['buckling UF raw'] == nominal['buckling_usage_factor']
    assert result['confidence'] == 'low' and result['low confidence']
    app.update_frame()
    text = ' '.join(_canvas_text(app._result_canvas).split())
    assert 'LOW CONFIDENCE' in text and 'MUCH HIGHER' in text


@pytest.mark.gui
@pytest.mark.parametrize('module, window, objects', [
    ('optimize_window', 'CreateOptimizeWindow', 'single'),
    ('optimize_multiple_window', 'CreateOptimizeMultipleWindow', 'multiple'),
    ('optimize_geometry', 'CreateOptGeoWindow', 'geometry'),
])
def test_optimiser_windows_show_low_confidence_of_the_chosen_panel(module, window, objects, monkeypatch):
    tk = pytest.importorskip('tkinter')
    root = _tk_root(tk)
    root.withdraw()
    cls = getattr(importlib.import_module('anystruct.' + module), window)
    structure = _wide()._FlatStructure
    structure.optimization_lateral_pressure = 0.01  # MPa, as the optimiser windows hold it
    feedback = _feedback()
    given = []
    real = feedback.optimised_panels_text
    monkeypatch.setattr(feedback, 'optimised_panels_text',
                        lambda solver, panels: given.extend(panels) or real(solver, panels))
    on = types.SimpleNamespace(get=lambda: True)
    stub = types.SimpleNamespace(
        _frame=root, _new_design_pressure=types.SimpleNamespace(get=lambda: 0.01),
        _new_check_buckling_semi_analytical=on, _new_check_semi_analytical_buckling=on,
        get_pressure_input=lambda line: {'lateral pressure': 0.01})
    stub._opt_results = (structure,) if objects == 'single' else {'line3': [structure]}
    stub._geo_results = {1: [1.0, [[[structure], None, True]]]}
    stub._result_label = tk.Label(root)
    try:
        cls._show_confidence(stub).join(120)
        for _ in range(200):
            root.update()
            if 'LOW' in stub._confidence_label.cget('text'):
                break
            root.after(20)
        assert 'MUCH HIGHER' in stub._confidence_label.cget('text')
        assert [round(pressure, 6) for _, _, pressure in given] == [10.0], 'the solver takes kPa'
    finally:
        root.destroy()
