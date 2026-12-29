"""Findings of the second review of the old optimiser faults (FINAL-r2 of review-asof), 2026-12-28."""
import copy

import pytest

from anystruct import optimize as op
from tests import test_review_of1_20261228 as of1
from tests import test_review_r3_20261228 as r3
from tests import test_review_r4_20261228 as r4

application = r4.application


# -- 1. Return installs only if nothing the line's check depends on has changed ----------------------------------------
def _load(app, name):
    return next(load for load in app._line_to_struc['line3'][3] if load.get_name() == name)


def _factor(app, column, value):
    app._new_load_comb_dict[('dnva', 'line3', 'loaded_static')][column].set(value)


def _tank(app, name, value):
    tank = app._tank_dict['comp' + str(int(app.get_compartments_for_line('line3')[0]))]
    setattr(tank, name, value)


def _structure(app):
    return app._line_to_struc['line3'][0]


INPUTS = {
    'fatigue load': lambda app: setattr(_load(app, 'loaded_bottom_FLS'), 'poly_const', 585.85),
    'design load below the highest': lambda app: setattr(_load(app, 'ballast_static'), 'static_draft', 4.0),
    'new load': lambda app: app._line_to_struc['line3'][3].pop(),
    'load factor': lambda app: _factor(app, 0, 0.9),
    'load switched off': lambda app: _factor(app, 2, 0),
    'tank density': lambda app: _tank(app, 'density', 1200),
    'tank overpressure': lambda app: _tank(app, 'added_pressure', 30000),
    'acceleration': lambda app: app._accelerations_dict.update(dyn_loaded=5.0),
    'point moved': lambda app: app._point_dict['point' + str(app._line_dict['line3'][0])].__setitem__(1, 0.5),
    'fatigue data': lambda app: setattr(app._line_to_struc['line3'][2], '_dff', 10),
    'stress': lambda app: setattr(_structure(app).Plate, '_sigma_x1', 250),
    'material': lambda app: setattr(_structure(app).Stiffener, '_mat_yield', 235e6),
    'material factor': lambda app: setattr(_structure(app).Plate, '_mat_factor', 1.3),
    'method of the line': lambda app: setattr(_structure(app).Plate, '_puls_method', 'changed'),
    'girder support': lambda app: setattr(_structure(app), '_stf_end_support', 'Sniped'),
}


def _searched(tk, app):
    window = r4._single_window(tk, app, 'line3', r4.PRESCRIPTIVE, True)
    r4._set_bounds(window, 28)
    window.run_optimizaion()
    assert window._opt_results[0] is not None
    return window


def _returns(tk, app, window, monkeypatch):
    monkeypatch.setattr(tk.messagebox, 'askyesno', lambda *args, **kwargs: True)
    del app.messages[:]
    window.save_and_close()
    return not window._frame.winfo_exists()


@pytest.mark.gui
@pytest.mark.parametrize('kind', INPUTS)
def test_return_refuses_after_a_change_of_an_input_of_the_line(application, kind, monkeypatch):
    tk, app = application
    window = _searched(tk, app)
    INPUTS[kind](app)
    before = r4._model(app)
    assert not _returns(tk, app, window, monkeypatch)
    assert r4._model(app) == before
    assert any('Nothing is installed' in message and 'line3' in message for message in app.messages)


def _select(app, line):
    app._active_line, app._line_is_active = line, True
    app.set_selected_variables(line)
    app.update_frame(force_recalc=True)


@pytest.mark.gui
def test_return_is_not_refused_after_selecting_redrawing_and_saving(application, monkeypatch, tmp_path):
    tk, app = application
    window = _searched(tk, app)
    for line in ('line4', 'line1', 'line3'):
        _select(app, line)
    app._parent.update()
    app.savefile(filename=str(tmp_path / 'saved.txt'))
    assert (tmp_path / 'saved.txt').exists()
    assert _returns(tk, app, window, monkeypatch), app.messages


@pytest.mark.gui
def test_the_multiple_return_refuses_after_a_fatigue_load_change(application, monkeypatch):
    tk, app = application
    window = r4._multiple(tk, app, ['line4', 'line3'], r4.PRESCRIPTIVE, True, False)
    window.run_optimizaion()
    INPUTS['fatigue load'](app)
    before = r4._model(app)
    assert not _returns(tk, app, window, monkeypatch)
    assert r4._model(app) == before


@pytest.mark.gui
def test_the_cylinder_return_refuses_after_a_load_change(application, monkeypatch):
    tk, app = application
    window = of1._open(tk, app, 'cylinder')
    window.run_optimizaion()
    INPUTS['fatigue load'](app)
    before = r4._model(app)
    assert not _returns(tk, app, window, monkeypatch)
    assert r4._model(app) == before


# -- 2. cones: the stresses come from the forces and the candidate's geometry, and are not scaled as well -------------
CONES = ['Unstiffened conical shell (Force input)', 'Unstiffened conical shell (Stress input)']


def _cone_stresses(cylinder):
    """The stresses the forces and the pressure give at the small end of the cone."""
    shell = cylinder.ShellObj
    state = cylinder.conical_stress_state(min(shell.cone_r1, shell.cone_r2))
    return [state[name] for name in ('sasd', 'smsd', 'tTsd', 'tQsd')]


@pytest.mark.gui
@pytest.mark.parametrize('domain', CONES, ids=['force', 'stress'])
def test_a_cone_is_checked_and_installed_with_the_stresses_of_its_forces(application, domain):
    tk, app = application
    original = app.new_structure

    def add_structure(*args, **kwargs):
        if 'Stress' in domain:
            app._new_shell_stress_or_force.set(2)  # as the radio button does
            # The main window converts these to forces a thousand times too large (mm); keep the cone passing.
            app._new_shell_smsd.set(-0.01)
            app._new_shell_tTsd.set(0.002)
        return original(*args, **kwargs)

    app.new_structure = add_structure
    r4._cylinder_line(app, domain)
    parent = copy.deepcopy(app._line_to_struc['line3'][5])
    expected = copy.deepcopy(parent)
    expected.shsd = expected.shsd  # ANYbuckling notes here whether it is the pressure's hoop stress
    expected.ShellObj.thk = 0.04
    expected_uf = expected.get_utilization_factors()['Unstiffened conical shell']
    hoop = expected.get_utilization_factors()['Unstiffened conical shell detailed']['additional shsd']
    assert (hoop == 0) == ('Force' in domain)
    if hoop:  # an additional hoop stress given as stress input is scaled with the thickness, as before
        expected_uf = None

    window = r4._cylinder_window(tk, app, True)
    r4._single_candidate(window, 40)
    for fup in (0.0, 0.5, 1.0):
        window._new_fup.set(fup)
        window.run_optimizaion()
        chosen = window._opt_results[0]
        assert chosen is not None
        assert [chosen.sasd, chosen.smsd, chosen.tTsd, chosen.tQsd] == pytest.approx(_cone_stresses(chosen), rel=1e-9)
        checked = chosen.get_utilization_factors()
        scale = 30 / (30 + fup * 10)
        assert checked['Unstiffened conical shell detailed']['additional shsd'] == pytest.approx(hoop * scale, abs=1e-6)
        if expected_uf is not None:
            assert checked['Unstiffened conical shell'] == pytest.approx(expected_uf, rel=1e-9)
    uf = checked['Unstiffened conical shell']
    stresses = [chosen.sasd, chosen.smsd, chosen.tTsd, chosen.tQsd, chosen.shsd]
    window.save_and_close()
    installed = app._line_to_struc['line3'][5]
    assert [installed.sasd, installed.smsd, installed.tTsd, installed.tQsd, installed.shsd] == stresses
    shown = app.get_color_and_calc_state()['cylinder']['line3']
    assert shown['Unstiffened conical shell'] == pytest.approx(uf, rel=1e-9)


@pytest.mark.gui
def test_an_edited_pressure_of_a_force_input_cone_is_not_added_twice(application):
    tk, app = application
    r4._cylinder_line(app, CONES[0])
    window = r4._cylinder_window(tk, app, True)
    r4._single_candidate(window, 40)
    window._new_design_pressure.set(window._new_design_pressure.get() * 2)
    window.run_optimizaion()
    chosen = window._opt_results[0]
    assert chosen.get_utilization_factors()['Unstiffened conical shell detailed']['additional shsd'] == 0


# -- 3. the studies report every kind of cylinder the window offers --------------------------------------------------
KINDS = ['Unstiffened shell (Force input)', 'Unstiffened panel (Stress input)',
         'Longitudinal Stiffened shell  (Force input)', 'Longitudinal Stiffened panel (Stress input)',
         'Ring Stiffened shell (Force input)', 'Ring Stiffened panel (Stress input)',
         'Orthogonally Stiffened shell (Force input)', 'Orthogonally Stiffened panel (Stress input)',
         'Unstiffened conical shell (Force input)']


def _one_candidate(window, thickness):
    """Upper bounds equal to the lower ones: one candidate. get_x_opt, used elsewhere, fails for ring stiffeners."""
    for index, group in enumerate(window._new_geo_data):
        for column in range(len(group[0])):
            value = thickness if (index, column) == (0, 0) else group[0][column].get()
            for end, content in ((0, value), (1, 0.0), (2, value)):
                group[end][column].set(content)


@pytest.mark.gui
@pytest.mark.parametrize('domain', KINDS)
def test_the_studies_give_weight_and_cost_for_every_kind_of_cylinder(application, domain, monkeypatch):
    tk, app = application
    for part in ('stf', 'frame'):  # ring sections that pass; the search keeps them, whatever the bounds say
        getattr(app, f'_new_shell_ring_{part}_hw').set(500)
        getattr(app, f'_new_shell_ring_{part}_tw').set(30)
    r4._cylinder_line(app, domain)
    window = r4._cylinder_window(tk, app, True)
    _one_candidate(window, 40)
    for entry in (window._new_sasd, window._new_smsd, window._new_tTsd, window._new_tQsd, window._new_shsd,
                  window._new_design_pressure):
        entry.set(entry.get() * 0.5)  # light enough for every kind to have an optimum
    reports, rows = [], []
    window._show_cost_study_report = reports.append
    window._show_weight_weld_study_results = rows.extend
    window._new_weld_study_delta.set(1.0)
    monkeypatch.setattr(tk.messagebox, 'askyesno', lambda *args, **kwargs: True)

    window.run_weight_weld_study()
    assert len(rows) == 2 and all(row['status'] == 'OK' and row['weight'] > 0 for row in rows), (rows, app.messages)
    window.run_cost_study({'steel': 1.0, 'weld': 1.0})
    assert len(reports) == 1 and window._opt_results[0] is not None, app.messages
    # Counted by hand: the weight in _hand_weight; the weld of r 3 m, 10 m long, thk 40 mm and webs of 30 mm: the
    # largest leg, 12 mm, so 0.5 * 0.012^2 * 7850 = 0.5652 kg/m; circumference 18.8496 m; two lines for each T:
    #   longitudinals: 18.8496 / 0.8 = 23.5619 of 10 m, 471.239 m, 266.344 kg
    #   ring stiffeners, pitch 5 m: 2, 75.398 m, 42.615 kg; heavy frames, pitch 2.5 m: 4, 150.796 m, 85.230 kg
    chosen = window._opt_results[0]
    from tests.test_review_of3_20261228 import _hand_weight  # that module imports this one
    weight = _hand_weight(chosen)
    weld = {'Unstiffened': 0, 'Longitudinal': 266.3442, 'Ring': 127.8452, 'Orthogonally': 394.1895}[domain.split()[0]]
    summary = dict(row[:2] for row in reports[0]['summary'])
    assert float(summary['Weight [kg]']) == pytest.approx(weight, abs=2e-3)
    assert float(summary['Total cost']) == pytest.approx(weight + weld, abs=2e-3)


# -- 4. closing an optimiser window stops its search before the next solve --------------------------------------------
def _closed_during_the_first_solve(window, monkeypatch):
    """Queue the close while the first solve runs, as a click does; the list gets one entry per solve."""
    solves, original = [], op.run_optmizataion

    def solve(*args, **kwargs):
        solves.append(window._frame.winfo_exists())
        if len(solves) == 1:
            window._frame.after(0, window._frame.destroy)
        return original(*args, **kwargs)

    monkeypatch.setattr(op, 'run_optmizataion', solve)
    return solves


def _start(window, what, monkeypatch, tk):
    monkeypatch.setattr(tk.messagebox, 'askyesno', lambda *args, **kwargs: True)
    if what == 'run':
        window.run_optimizaion()
    elif what == 'cost':
        window.run_cost_study({'steel': 1.0, 'weld': 1.0})
    else:
        window._new_weld_study_delta.set(0.5)
        window.run_weight_weld_study()


@pytest.mark.gui
@pytest.mark.parametrize('what', ['run', 'cost', 'weld'])
@pytest.mark.parametrize('kind', ['single', 'cylinder'])
def test_closing_the_window_stops_the_search_without_errors(application, kind, what, monkeypatch):
    tk, app = application
    window = of1._open(tk, app, kind)
    solves = _closed_during_the_first_solve(window, monkeypatch)
    before = r4._model(app)
    del app.messages[:]
    _start(window, what, monkeypatch, tk)
    assert solves == [1]
    assert not app.messages and r4._model(app) == before


@pytest.mark.gui
def test_closing_the_multiple_window_stops_before_the_next_line(application, monkeypatch):
    tk, app = application
    window = r4._multiple(tk, app, ['line4', 'line3'], r4.PRESCRIPTIVE, True, False)
    solves = _closed_during_the_first_solve(window, monkeypatch)
    del app.messages[:]
    window.run_optimizaion()
    assert solves == [1] and not app.messages


@pytest.mark.gui
def test_closing_the_span_window_stops_before_the_next_spacing(application, monkeypatch, tmp_path):
    from anystruct import optimize_geometry

    tk, app = application
    window = optimize_geometry.CreateOptGeoWindow(tk.Toplevel(app._parent), app)
    window._show_weight_figure = lambda *args: None
    window._active_points = ['point1', 'point4', 'point8', 'point5']
    r3._no_buckling(window)
    r3._set_bounds(window, 24)
    window._new_opt_span_min.set(3)
    window._new_opt_span_max.set(4)
    window._new_harmonize_spacing.set(True)
    window._new_spacing_upper.set(window._new_spacing_lower.get() + 3 * window._new_delta_spacing.get())
    monkeypatch.chdir(tmp_path)
    solves = _closed_during_the_first_solve(window, monkeypatch)
    del app.messages[:]
    window.run_optimizaion()
    assert solves == [1] and not app.messages
