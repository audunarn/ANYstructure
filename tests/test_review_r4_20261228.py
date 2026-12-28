"""Round trips of the optimisers: optimise -> Return -> the main window calculates the line."""
import copy
import math
import os
import types

import pytest

from anystruct import calc_structure as calc
from anystruct import solver_feedback

PRESCRIPTIVE = 'DNV-RP-C201 - prescriptive'
SEMI = 'SemiAnalytical S3/U3'
METHODS = [PRESCRIPTIVE, SEMI]
# The line holds the very panel the optimiser accepted, so only floating point noise is allowed.
UF_TOLERANCE = 1e-9
STRESSES = ('sigma_y1', 'sigma_y2', 'sigma_x1', 'sigma_x2', 'tau_xy')


@pytest.fixture
def application(monkeypatch):
    tk = pytest.importorskip('tkinter')
    from anystruct import main_application

    monkeypatch.setattr(main_application.Application, '_prompt_startup_calculation_mode', lambda self: None)
    # The redraw that a window resize starts 150 ms later restores the selected line's entries, among them the
    # material factor set below. It comes when the desktop sends a resize, so it must not reach these tests.
    monkeypatch.setattr(main_application.Application, '_finish_resize', lambda self: None)
    messages = []
    for name in ('showinfo', 'showerror', 'showwarning'):
        monkeypatch.setattr(tk.messagebox, name,
                            lambda *args, **kwargs: messages.append(f'{args} {kwargs}'))
    root = tk.Tk()
    root.withdraw()
    try:
        app = main_application.Application(root)
        app.open_example()
        root.update()  # pending redraws first: they set the entries from the lines
        app._new_material_factor.set(1.1)  # not the factor of the lines (1.15)
        app.messages = messages
        yield tk, app
    finally:
        root.destroy()


def _plain(value):
    if isinstance(value, dict):
        return {key: _plain(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(item) for item in value]
    if isinstance(value, float):
        return 'nan' if math.isnan(value) else float(value)
    return value


def _properties(app, line):
    return _plain(app._line_to_struc[line][0].get_main_properties())


def _model(app):
    return {line: (_properties(app, line), _cylinder(app, line)) for line in app._line_to_struc}


def _cylinder(app, line):
    cylinder = app._line_to_struc[line][5]
    return None if cylinder is None else _plain(cylinder.get_all_properties())


def _main_uf(app, line, method):
    """The usage factor the main window calculates for the line with the chosen method."""
    app._new_buckling_method.set(method)
    app._line_to_struc[line][0].need_recalc = True
    state = app.get_color_and_calc_state()
    if method == SEMI:
        result = state['SemiAnalytical'][line]
        selected = app._line_to_struc[line][0].Plate.get_puls_method()
        return result['buckling UF' if selected == 'buckling' else 'ultimate UF']
    structure = app._line_to_struc[line][0]
    return max(uf for _, uf in solver_feedback.prescriptive_usage_factors(
        solver_feedback.checked_prescriptive(structure.plate_buckling())))


def _accepted_uf(all_checks, method):
    return all_checks[8] if method == SEMI else all_checks[3]


def _check_method(window, method, multiple=False):
    for name in ('sec_mod', 'min_pl_thk', 'shear_area', 'fatigue', 'slamming', 'local_buckling'):
        getattr(window, f'_new_check_{name}').set(False)
    window._new_check_buckling.set(method == PRESCRIPTIVE)
    semi = '_new_check_semi_analytical_buckling' if multiple else '_new_check_buckling_semi_analytical'
    getattr(window, semi).set(method == SEMI)


def _set_bounds(window, plate_thk, **more):
    values = dict(spacing=700, pl_thk=plate_thk, web_h=500, web_thk=16, fl_w=200, fl_thk=30, **more)
    for name, value in values.items():
        for end in ('upper', 'lower'):
            getattr(window, f'_new_{name}_{end}').set(value)
    window._new_processes.set(1)


def _add_girder(app, line):
    structure = app._line_to_struc[line][0]
    properties = copy.deepcopy(structure.get_main_properties())
    # A short girder strong enough to pass under the pressure of the line.
    properties['Plate']['girder_lg'] = properties['Stiffener']['girder_lg'] = [3.0, 'm']
    girder = copy.deepcopy(properties['Plate'])
    for key, value in (('stf_web_height', 1.2), ('stf_web_thk', 0.04), ('stf_flange_width', 0.5),
                       ('stf_flange_thk', 0.06)):
        girder[key] = [value, 'm']
    girder['stf_type'] = ['T', '']
    girder['spacing'] = [structure.Plate.girder_lg, 'm']
    properties['main dict']['calculation domain'] = ['Flat plate, stiffened with girder', '']
    app._line_to_struc[line][0] = calc.AllStructure(
        Plate=calc.CalcScantlings(properties['Plate']), Stiffener=calc.CalcScantlings(properties['Stiffener']),
        Girder=calc.CalcScantlings(girder), main_dict=properties['main dict'])


def _check_round_trip(app, line, method, chosen_properties, all_checks, pressure_mpa):
    assert _properties(app, line) == chosen_properties
    assert app.get_highest_pressure(line)['normal'] / 1e6 == pytest.approx(pressure_mpa, rel=1e-12)
    assert app._line_to_struc[line][0].Plate.mat_factor == 1.1
    accepted = _accepted_uf(all_checks, method)
    assert accepted <= 1.0
    uf = _main_uf(app, line, method)
    if method == SEMI:  # the optimiser holds usage factor / acceptance, the window the usage factor
        uf /= _acceptance(app, line)
    assert uf == pytest.approx(accepted, rel=UF_TOLERANCE)


def _acceptance(app, line):
    return app.get_color_and_calc_state()['SemiAnalytical'][line]['acceptance']


def _accepted_checks(results, chosen):
    """all_checks of the accepted candidate among the tried ones."""
    return next(item[3] for item in results[-1] if item[0] is True)


def _single_window(tk, app, line, method, scale, girder=False, span_change=0.0):
    from anystruct import optimize_window

    if girder:
        _add_girder(app, line)
    app._active_line, app._line_is_active = line, True
    app._new_scale_stresses.set(scale)
    app._new_buckling_method.set(method)
    window = optimize_window.CreateOptimizeWindow(tk.Toplevel(app._parent), app)
    _check_method(window, method)
    window._new_span.set(window._new_span.get() + span_change)
    return window


@pytest.mark.gui
def test_a_pending_resize_of_the_main_window_does_not_undo_the_factor_of_these_tests(application):
    """A redraw of the selected line restores its factor; a resize starts one 150 ms later, whenever that is."""
    tk, app = application
    app._active_line, app._line_is_active = 'line3', True
    app._resize_after_id = app._parent.after(0, app._finish_resize)
    app._parent.update()
    assert app._new_material_factor.get() == 1.1


@pytest.mark.gui
@pytest.mark.parametrize('scale', [True, False], ids=['scale', 'no-scale'])
@pytest.mark.parametrize('method, girder', [(PRESCRIPTIVE, False), (SEMI, False), (PRESCRIPTIVE, True)],
                         ids=['prescriptive', 'semi', 'girder'])
def test_single_return(application, method, girder, scale):
    tk, app = application
    old_span = app._line_to_struc['line3'][0].Plate.span
    window = _single_window(tk, app, 'line3', method, scale, girder=girder, span_change=0.5)
    more = dict(girder_web_h=1200, girder_web_thk=40, girder_fl_w=500, girder_fl_thk=60) if girder else {}
    _set_bounds(window, 28, **more)
    window.run_optimizaion()
    chosen = window._opt_results[0]
    assert chosen is not None
    chosen_properties = _plain(chosen.get_main_properties())
    assert chosen.Plate.span == pytest.approx(old_span + 0.5, abs=1e-4)
    checks = _accepted_checks(window._opt_results, chosen)
    text = window._result_label.cget('text')
    assert 'material factor' in text and '1.15' in text and '1.1' in text and 'Return' in text
    pressure = window._new_design_pressure.get()
    window.save_and_close()
    _check_round_trip(app, 'line3', method, chosen_properties, checks, pressure)


@pytest.mark.gui
def test_single_return_without_a_result_changes_nothing(application):
    tk, app = application
    window = _single_window(tk, app, 'line3', PRESCRIPTIVE, True, span_change=0.5)
    before = _model(app)
    window.save_and_close()  # nothing run
    assert _model(app) == before
    window = _single_window(tk, app, 'line3', PRESCRIPTIVE, True, span_change=0.5)
    _set_bounds(window, 1)
    window._new_check_min_pl_thk.set(True)
    window.run_optimizaion()
    assert window._opt_results is None or window._opt_results[0] is None
    window.save_and_close()
    assert _model(app) == before
    assert any('No results' in message for message in app.messages)


def _multiple(tk, app, lines, method, scale, harmonise, plate_thk=28):
    from anystruct import optimize_multiple_window

    app._multiselect_lines = list(lines)
    app._new_scale_stresses.set(scale)
    app._new_buckling_method.set(method)
    window = optimize_multiple_window.CreateOptimizeMultipleWindow(tk.Toplevel(app._parent), app)
    window._active_lines = list(lines)
    _check_method(window, method, multiple=True)
    _set_bounds(window, plate_thk)
    window._new_harmonizer.set(harmonise)
    return window


@pytest.mark.gui
@pytest.mark.parametrize('scale', [True, False], ids=['scale', 'no-scale'])
@pytest.mark.parametrize('method, girder', [(PRESCRIPTIVE, False), (SEMI, False), (PRESCRIPTIVE, True)],
                         ids=['prescriptive', 'semi', 'girder'])
@pytest.mark.parametrize('harmonise', [False, True], ids=['multiple', 'harmonised'])
def test_multiple_return(application, method, girder, scale, harmonise):
    tk, app = application
    lines = ['line3', 'line4']
    if girder:
        for line in lines:
            _add_girder(app, line)
    window = _multiple(tk, app, lines, method, scale, harmonise)
    window.run_optimizaion()
    chosen = {line: window._opt_results[line][0] for line in lines}
    assert all(item is not None for item in chosen.values())
    properties = {line: _plain(item.get_main_properties()) for line, item in chosen.items()}
    checks = {line: _accepted_checks(window._opt_results[line], chosen[line]) for line in lines}
    pressures = {line: window.get_pressure_input(line)['lateral pressure'] for line in lines}
    text = window._confidence_label.cget('text')
    assert all(f'{line}: ' in text for line in lines) and 'material factor' in text and 'Return' in text
    window.save_and_close()
    for line in lines:
        _check_round_trip(app, line, method, properties[line], checks[line], pressures[line])


@pytest.mark.gui
def test_multiple_return_without_a_result_changes_nothing(application):
    tk, app = application
    before = _model(app)
    window = _multiple(tk, app, ['line3'], PRESCRIPTIVE, True, False, plate_thk=1)
    window.save_and_close()  # nothing run
    window._new_check_min_pl_thk.set(True)
    window.run_optimizaion()
    assert window._opt_results['line3'][0] is None
    window.save_and_close()
    assert _model(app) == before
    # A line selected after the run has no result either.
    window._active_lines = ['line3', 'line4']
    window.save_and_close()
    assert _model(app) == before


CYLINDERS = ['Unstiffened conical shell (Force input)', 'Longitudinal Stiffened shell (Force input)',
             'Longitudinal Stiffened panel (Stress input)', 'Unstiffened shell (Force input)']


def _cylinder_line(app, domain):
    """A lightly loaded cylinder on line3, made as a user does: inputs, then 'add structure'."""
    app._active_line, app._line_is_active = 'line3', True
    app.set_selected_variables('line3')
    app._new_calculation_domain.set(domain)
    for name, value in (('Nsd', 500), ('Msd', 500), ('M2sd', 0), ('Tsd', 50), ('Qsd', 50), ('Q2sd', 0),
                        ('sasd', -20), ('smsd', -10), ('tTsd', 2), ('tQsd', 1), ('psd', -0.05), ('shsd', -5),
                        ('thk', 30), ('radius', 3000), ('cone_r1', 2000), ('cone_r2', 3000), ('cone_length', 3000)):
        getattr(app, f'_new_shell_{name}').set(value)
    for name, value in (('web_h', 300), ('web_t', 12), ('fl_w', 100), ('fl_t', 20)):
        getattr(app, f'_new_stf_{name}').set(value)
    app.new_structure()
    assert app._line_to_struc['line3'][5] is not None


def _cylinder_window(tk, app, scale):
    from anystruct import optimize_cylinder

    app._new_scale_stresses.set(scale)
    window = optimize_cylinder.CreateOptimizeCylinderWindow(tk.Toplevel(app._parent), app)
    window._new_processes.set(1)
    return window


def _single_candidate(window, thickness):
    """Bounds that hold one candidate: the present cylinder with the given shell thickness."""
    cylinder = window._initial_cylinder_obj
    for index, group in enumerate(cylinder.get_x_opt()):
        for column, value in enumerate(group):
            if column >= len(window._new_geo_data[index][0]) or isinstance(value, str):
                continue
            value = 0.0 if value is None or math.isnan(value) else float(value) * 1000
            if index == 0 and column == 0:
                value = thickness
            for end, content in ((0, value), (1, 0.0), (2, value)):
                window._new_geo_data[index][end][column].set(content)


def _cylinder_factors(cylinder):
    factors = copy.deepcopy(cylinder).get_utilization_factors()
    return {key: value for key, value in factors.items() if isinstance(value, float)}


@pytest.mark.gui
@pytest.mark.parametrize('scale', [True, False], ids=['scale', 'no-scale'])
@pytest.mark.parametrize('domain', CYLINDERS)
def test_cylinder_return(application, domain, scale):
    tk, app = application
    _cylinder_line(app, domain)
    window = _cylinder_window(tk, app, scale)
    _single_candidate(window, 40)
    window.run_optimizaion()
    chosen = window._opt_results[0]
    assert chosen is not None, app.messages
    properties = _plain(chosen.get_all_properties())
    accepted = _cylinder_factors(chosen)
    flat = _properties(app, 'line3')
    window.save_and_close()
    assert _cylinder(app, 'line3') == properties
    assert chosen.ShellObj.thk == pytest.approx(0.040)
    assert app._line_to_struc['line3'][5].mat_factor == 1.15  # the shell's own factor
    assert _properties(app, 'line3') == flat
    app._line_to_struc['line3'][0].need_recalc = True
    state = app.get_color_and_calc_state()['cylinder']['line3']
    for key, value in accepted.items():
        assert state[key] == pytest.approx(value, rel=UF_TOLERANCE), key


@pytest.mark.gui
@pytest.mark.parametrize('scale', [True, False], ids=['scale', 'no-scale'])
@pytest.mark.parametrize('domain', CYLINDERS[:2])
def test_cylinder_return_without_a_result_changes_nothing(application, domain, scale):
    tk, app = application
    _cylinder_line(app, domain)
    before = _model(app)
    window = _cylinder_window(tk, app, scale)
    window.save_and_close()  # nothing run
    assert _model(app) == before
    window = _cylinder_window(tk, app, scale)
    _single_candidate(window, 1)
    window.run_optimizaion()
    assert window._opt_results is None or window._opt_results[0] is None
    window.save_and_close()
    assert _model(app) == before


# -- the pressure the user optimised for is not the one of the loads ---------------------------------------------------
@pytest.mark.gui
def test_return_says_that_a_changed_design_pressure_does_not_change_the_loads(application):
    tk, app = application
    window = _single_window(tk, app, 'line3', PRESCRIPTIVE, True)
    _set_bounds(window, 28)
    window._new_design_pressure.set(0.1)
    window.run_optimizaion()
    text = window._result_label.cget('text')
    assert 'Return does not change the loads' in text and '100 kPa' in text


# -- harmonising checks a girder with the prescriptive method ---------------------------------------------------------
@pytest.mark.gui
def test_no_girder_warning_when_harmonising_has_checked_the_girder(application):
    tk, app = application
    for line in ('line3', 'line4'):
        _add_girder(app, line)
    window = _multiple(tk, app, ['line3', 'line4'], PRESCRIPTIVE, True, True)
    window.run_optimizaion()
    for line in ('line3', 'line4'):
        chosen = window._opt_results[line][0]
        assert chosen is not None and chosen.Girder is not None
        assert not solver_feedback.not_checked_lines([('', chosen)])
    assert 'NOT checked' not in window._confidence_label.cget('text')


@pytest.mark.gui
def test_harmonising_refuses_a_girder_that_fails(application):
    tk, app = application
    for line in ('line3', 'line4'):
        _add_girder(app, line)
    window = _multiple(tk, app, ['line3', 'line4'], PRESCRIPTIVE, True, True)
    window.run_optimizaion()
    assert window._opt_results['line4'][0] is not None
    app._line_to_struc['line4'][0].Girder._web_th = 0.001
    assert window.opt_harmonizer_historic() is False


# -- every chosen check that cannot run is named ----------------------------------------------------------------------
CHECKS = {0: ('Section modulus', 'get_dnv_min_section_modulus'), 1: ('Minimum plate', 'get_dnv_min_thickness'),
          2: ('Shear area', 'get_minimum_shear_area'), 3: ('Buckling', 'plate_buckling'),
          4: ('Fatigue', 'get_total_damage'), 5: ('Slamming', 'check_all_slamming'),
          6: ('Local buckling', 'local_buckling')}


def _panel(kind):
    from tests import test_review_r3_20261228 as r3

    structure = r3._structure(girder=kind == 'girder')
    if kind == 'unstiffened':
        structure = calc.AllStructure(Plate=structure.Plate, Stiffener=None, Girder=None,
                                      main_dict=r3.ex.prescriptive_main_dict)
    return structure


@pytest.mark.parametrize('kind', ['stiffened', 'unstiffened', 'girder'])
@pytest.mark.parametrize('index, slamming', [(0, 0), (1, 0), (2, 0), (3, 0), (4, 0), (5, 0), (5, 1000), (6, 0)])
def test_the_note_is_there_if_and_only_if_the_check_did_not_run(kind, index, slamming, monkeypatch):
    from anystruct import optimize as op
    from tests import test_review_r3_20261228 as r3

    word, method = CHECKS[index]
    ran = []
    for cls in (calc.AllStructure, calc.CalcScantlings, calc.CalcFatigue):
        original = getattr(cls, method, None)
        if original is not None:
            def spy(*args, _original=original, **kwargs):
                ran.append(True)
                return _original(*args, **kwargs)
            monkeypatch.setattr(cls, method, spy)
    checks = [False] * 10
    checks[index] = True
    structure = _panel(kind)
    x = r3._x(structure, 0.04, 0.45)
    if kind == 'unstiffened':
        x = [x[0], x[1], 0.0, 0.0, 0.0, 0.0] + x[6:]
    structure.lat_press = 0.0
    results = op.any_smart_loop(x, x, r3.DELTAS, structure, 0.0, const_chk=tuple(checks), processes=1,
                                slamming_press=slamming)
    tried = results[-1]
    assert len(tried) == 1
    noted = any(check.startswith(word) for check, _ in op.unchecked_checks(structure, checks, None, None, slamming))
    assert noted is not bool(ran), (ran, tried[0][1])
    if tried[0][0]:
        assert ('NOT checked' in tried[0][1]) is noted
    if index == 5 and not slamming:
        assert 'no slamming pressure' in solver_feedback.not_checked_lines(
            [('', types.SimpleNamespace(not_checked=op.unchecked_checks(structure, checks, None, None, 0)))])[0]


@pytest.mark.gui
def test_an_unstiffened_panel_cannot_choose_stiffener_checks(application):
    tk, app = application
    structure = app._line_to_struc['line3'][0]
    app._line_to_struc['line3'][0] = calc.AllStructure(Plate=structure.Plate, Stiffener=None, Girder=None,
                                                       main_dict=structure.get_main_properties()['main dict'])
    window = _single_window(tk, app, 'line3', PRESCRIPTIVE, True)
    states = {}
    for widget in window._frame.winfo_children():
        if isinstance(widget, tk.Checkbutton):
            states[str(widget.cget('variable'))] = str(widget.cget('state'))
    for name in ('sec_mod', 'shear_area', 'slamming', 'local_buckling'):
        assert states[str(getattr(window, f'_new_check_{name}'))] == 'disabled', name
    assert states[str(window._new_check_min_pl_thk)] == 'normal'


# -- FE: a missing selected usage factor ------------------------------------------------------------------------------
@pytest.mark.parametrize('item', [
    {'result': {'plate lateral pressure UF': 0.4}},
    {'result': {'method': 'SemiAnalytical S3/U3', 'buckling UF': 0.2, 'plate lateral pressure UF': 0.4}},
    {'calculation_method': 'ML-Numeric (PULS based)', 'result': {'buckling UF': 0.2, 'ultimate UF': 0.3}},
], ids=['pressure-only', 'semi', 'numeric'])
def test_a_missing_selected_usage_factor_fails(item):
    from anystruct import fe_plate_fields

    assert fe_plate_fields._selected_uf_from_buckling_result(item) == math.inf
    panel = types.SimpleNamespace(field_id='F1', anystructure_input={}, buckling_result=item, stress=None,
                                  usage_factor=math.inf, low_confidence=False)
    assert 'Governing UF: inf' in fe_plate_fields.format_panel_buckling_details(panel)


# -- girder lines with a method that does not cover girders -----------------------------------------------------------
def _canvas_text(canvas):
    return ' '.join(canvas.itemcget(item, 'text') for item in canvas.find_all() if canvas.type(item) == 'text')


@pytest.mark.gui
@pytest.mark.parametrize('method', [SEMI, 'ML-Numeric (PULS based)', PRESCRIPTIVE], ids=['semi', 'numeric', 'prescr'])
def test_the_main_window_says_that_the_girder_is_not_covered(application, method):
    tk, app = application
    _add_girder(app, 'line3')
    app._active_line, app._line_is_active = 'line3', True
    app._new_buckling_method.set(method)
    app.update_frame()
    text = ' '.join(_canvas_text(canvas) for canvas in (app._result_canvas,))
    note = 'Girder NOT checked' in text
    assert note is (method != PRESCRIPTIVE)
    if note:
        assert 'prescriptive covers it' in text


@pytest.mark.gui
@pytest.mark.parametrize('method, girder', [(SEMI, True), (SEMI, False), (PRESCRIPTIVE, True)])
def test_the_report_says_that_the_girder_is_not_covered(application, method, girder, monkeypatch, tmp_path):
    from reportlab.pdfgen.textobject import PDFTextObject
    from anystruct import main_application

    tk, app = application
    if girder:
        _add_girder(app, 'line3')
    app._new_buckling_method.set(method)
    app.update_frame()
    drawn = []
    real_line = PDFTextObject.textLine
    monkeypatch.setattr(PDFTextObject, 'textLine',
                        lambda self, text='': drawn.append(text) or real_line(self, text))
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(os, 'startfile', lambda *args: None, raising=False)
    monkeypatch.setattr(main_application.filedialog, 'asksaveasfilename', lambda **kwargs: str(tmp_path / 'r.pdf'))
    app.report_generate()
    text = ' '.join(part.strip() for part in drawn)
    assert '*********** line3 ***********' in text
    assert ('Girder NOT checked' in text) is (girder and method == SEMI)


@pytest.mark.parametrize('method, girder', [(SEMI, True), (SEMI, False), (PRESCRIPTIVE, True)])
def test_the_fe_result_of_a_girder_panel_says_that_the_girder_is_not_covered(method, girder, monkeypatch):
    from anystruct import fe_plate_fields

    def member(field_item, role):
        if role == 'girder' and not girder:
            return None
        return types.SimpleNamespace(web_height_m=0.4 if role == 'stiffener' else 0.9, web_thickness_m=0.012,
                                     flange_width_m=0.15, flange_thickness_m=0.02, section_type='T')

    monkeypatch.setattr(fe_plate_fields, '_first_member_by_role', member)
    monkeypatch.setattr(fe_plate_fields, '_flat_structure_domain_for_field',
                        lambda field_item: 'Flat plate, stiffened with girder' if girder else 'Flat plate, stiffened')
    field_item = types.SimpleNamespace(field_id='F1', spacing_m=0.7, span_m=3.0, shell_section_thickness_m=0.02)
    stress = fe_plate_fields.PanelStress(field_id='F1', sigma_x1_mpa=50, sigma_x2_mpa=50, sigma_y1_mpa=20,
                                         sigma_y2_mpa=20, tau_xy_mpa=5, sample_count=4, reduction='mean')
    record = fe_plate_fields.calculate_field_buckling([field_item], [stress], calculation_method=method)[0]
    assert 'result' in record, record
    panel = types.SimpleNamespace(field_id='F1', anystructure_input={}, buckling_result=record, stress=None,
                                  usage_factor=record['usage_factor'])
    text = fe_plate_fields.format_panel_buckling_details(panel)
    assert ('Girder NOT checked' in text) is (girder and method == SEMI)
    session = fe_plate_fields.FeaBucklingSession(
        inp_path='', frd_path='', model=None, fields=(), panels=(panel,))
    assert any('Girder NOT checked' in note and 'F1' in note for note in session.diagnostics) \
        is (girder and method == SEMI)
