"""Findings of the review of the old optimiser faults (FINAL-r1 of review-asof), 2026-12-28."""
import copy
import math

import pytest

from anystruct import optimize as op
from tests import test_old_faults_20261228 as old
from tests import test_review_r3_20261228 as r3
from tests import test_review_r4_20261228 as r4

application = r4.application
DOMAIN = old.DOMAIN


def _descendants_grab(window):
    window._frame.update()
    holder = window._frame.grab_current()
    return None if holder is None else str(holder)


# -- 1. the record of a result follows the accepted candidate ---------------------------------------------------------
@pytest.mark.gui
def test_a_study_does_not_replace_the_record_of_the_accepted_result(application, monkeypatch):
    tk, app = application
    window = old._edited_pressure_window(tk, app, 0.1)
    before = r4._model(app)
    window._new_design_pressure.set(window._lateral_pressure)
    window._new_weld_study_delta.set(1.0)
    window._show_weight_weld_study_results = lambda rows: None
    questions = old._answers(monkeypatch, tk, True)
    window.run_weight_weld_study()
    del questions[:]
    monkeypatch.setattr(tk.messagebox, 'askyesno', lambda title, message, **kwargs: questions.append(message) or False)
    window.save_and_close()
    assert len(questions) == 1 and '100 kPa' in questions[0]
    assert r4._model(app) == before and window._frame.winfo_exists()

# -- 2. the grab, and Return only into the line of the result ---------------------------------------------------------
def _open(tk, app, kind):
    if kind == 'single':
        window = r4._single_window(tk, app, 'line3', r4.PRESCRIPTIVE, True)
        r4._set_bounds(window, 28)
    else:
        r4._cylinder_line(app, DOMAIN)
        window = r4._cylinder_window(tk, app, True)
        r4._single_candidate(window, 40)
    return window


def _toplevels(window):
    return [child for child in window._frame.winfo_children() if child.winfo_class() == 'Toplevel']


@pytest.mark.gui
@pytest.mark.parametrize('kind', ['single', 'cylinder'])
@pytest.mark.parametrize('closing', ['cancel', 'destroy', 'run'])
def test_the_grab_comes_back_when_the_cost_window_closes(application, kind, closing, monkeypatch):
    tk, app = application
    failed = []  # Tk only prints what a button's callback raises
    monkeypatch.setattr(app._parent, 'report_callback_exception', lambda *error: failed.append(error[1]))
    window = _open(tk, app, kind)
    window._show_cost_study_report = lambda report: None
    assert _descendants_grab(window) == str(window._frame)
    window.open_cost_study_window()
    child = _toplevels(window)[-1]
    assert _descendants_grab(window) == str(child)
    buttons = {widget.cget('text'): widget for widget in child.winfo_children() if widget.winfo_class() == 'Button'}
    if closing == 'cancel':
        buttons['Cancel'].invoke()
    elif closing == 'run':
        buttons['Run cost optimization'].invoke()
    else:
        child.destroy()  # also what the close box of the window does
    assert _descendants_grab(window) == str(window._frame)
    assert not failed and not app.messages, (failed, app.messages)


def _change(app, what):
    if what == 'other line':
        app._active_line = 'line4'
    elif what == 'line gone':
        del app._line_to_struc['line3']
    elif what == 'structure':
        structure = app._line_to_struc['line3'][0]
        (structure.Plate if structure is not None else app._line_to_struc['line3'][5].ShellObj).set_span(3.3)
    else:
        original = app.get_highest_pressure
        app.get_highest_pressure = lambda line: {**original(line), 'normal': original(line)['normal'] + 1000}


@pytest.mark.gui
@pytest.mark.parametrize('kind', ['single', 'cylinder'])
@pytest.mark.parametrize('what', ['other line', 'line gone', 'structure', 'loads'])
def test_return_installs_only_in_the_unchanged_line_of_the_result(application, kind, what, monkeypatch):
    tk, app = application
    window = _open(tk, app, kind)
    window.run_optimizaion()
    assert window._opt_results[0] is not None
    if what == 'structure' and kind == 'cylinder':
        app._line_to_struc['line3'][5].sasd += 1e6
    else:
        _change(app, what)
    before = r4._model(app)
    del app.messages[:]
    monkeypatch.setattr(tk.messagebox, 'askyesno', lambda *args, **kwargs: True)
    window.save_and_close()
    assert r4._model(app) == before and window._frame.winfo_exists()
    assert any('Nothing is installed' in message and 'line3' in message for message in app.messages)


@pytest.mark.gui
@pytest.mark.parametrize('what', ['line gone', 'structure', 'loads'])
def test_the_multiple_return_installs_only_in_unchanged_lines(application, what):
    tk, app = application
    window = r4._multiple(tk, app, ['line4', 'line3'], r4.PRESCRIPTIVE, True, False)
    window.run_optimizaion()
    assert all(window._opt_results[line][0] is not None for line in ('line3', 'line4'))
    _change(app, what)
    before = r4._model(app)
    del app.messages[:]
    window.save_and_close()
    assert r4._model(app) == before and window._frame.winfo_exists()
    assert any('Nothing is installed' in message and 'line3' in message for message in app.messages)

# -- 3. a check that passes gives no factor --------------------------------------------------------------------------
@pytest.mark.gui
def test_return_with_a_slamming_load_asks_when_the_line_fails(application, monkeypatch):
    tk, app = application
    window = r4._single_window(tk, app, 'line3', r4.PRESCRIPTIVE, True)
    r4._set_bounds(window, 28)
    window._slamming_pressure = 5e6  # the load of the line, as read when the window opens
    window._new_slamming_pressure.set(3e5)  # edited: the candidate passes it, and fails the load of the line
    window._new_check_slamming.set(True)
    window._new_design_pressure.set(0.1)
    window.run_optimizaion()
    assert window._opt_results[0] is not None
    questions = old._answers(monkeypatch, tk, False)
    window.save_and_close()
    assert len(questions) == 1 and 'None' not in questions[0]


@pytest.mark.parametrize('passes, value, text', [(True, None, 'passes'), (False, None, 'not available'),
                                                 (True, 0.5, '0.500'), (False, float('inf'), 'inf')])
def test_a_usage_factor_that_is_not_there_is_said(passes, value, text):
    from anystruct import solver_feedback
    assert text in solver_feedback.usage_text(value, passes)

# -- 4. the span window runs one search at a time --------------------------------------------------------------------
@pytest.mark.gui
def test_the_span_window_runs_no_queued_second_search(application, monkeypatch, tmp_path):
    from anystruct import optimize_geometry

    tk, app = application
    window = optimize_geometry.CreateOptGeoWindow(tk.Toplevel(app._parent), app)
    window._show_weight_figure = lambda *args: None
    window._active_points = ['point1', 'point4', 'point8', 'point5']
    r3._no_buckling(window)
    r3._set_bounds(window, 24)
    window._new_opt_span_min.set(3)
    window._new_opt_span_max.set(4)
    monkeypatch.chdir(tmp_path)
    states, original = [], op.run_optmizataion

    def run(*args, **kwargs):
        states.append(str(window.run_button.cget('state')))
        if len(states) == 1:
            window.run_button.invoke()
            window.run_optimizaion()
        return original(*args, **kwargs)

    monkeypatch.setattr(op, 'run_optmizataion', run)
    window.run_optimizaion()
    assert states == ['disabled']
    assert str(window.run_button.cget('state')) == 'normal'

# -- 6. the running time estimate of the multiple window --------------------------------------------------------------
@pytest.mark.gui
def test_the_estimate_of_the_multiple_window_is_not_zero_with_the_spacing_kept(application):
    from anystruct import optimize_multiple_window

    tk, app = application
    app._multiselect_lines = ['line3', 'line4']
    window = optimize_multiple_window.CreateOptimizeMultipleWindow(tk.Toplevel(app._parent), app)
    window._active_lines = ['line3', 'line4']
    assert window._keep_spacing.get()
    assert 1 <= window.get_running_time() <= 5  # 2 x 4375 candidates take about 2.3 s
    window._new_algorithm.set('random')
    window._new_algorithm_random_trials.set(100)
    assert window.get_running_time() >= 1

# -- 8. the Run button after an error ---------------------------------------------------------------------------------
def _look(button):
    return {name: str(button.cget(name)) for name in ('text', 'relief', 'bg', 'fg', 'state')}


def _fails(*args, **kwargs):
    raise RuntimeError('stopped')


@pytest.mark.gui
@pytest.mark.parametrize('kind', ['single', 'cylinder', 'multiple'])
@pytest.mark.parametrize('study', [False, True], ids=['run', 'study'])
def test_the_run_button_is_restored_after_an_error(application, kind, study, monkeypatch):
    tk, app = application
    if study and kind == 'multiple':
        pytest.skip('the multiple window has no study')
    if kind == 'multiple':
        window = r4._multiple(tk, app, ['line3'], r4.PRESCRIPTIVE, True, False)
    else:
        window = _open(tk, app, kind)
    before = _look(window.run_button)
    monkeypatch.setattr(op, 'run_optmizataion', _fails)
    del app.messages[:]
    with pytest.raises(RuntimeError):
        if study:
            window.run_cost_study({'steel': 1.0, 'weld': 1.0})
        else:
            window.run_optimizaion()
    assert _look(window.run_button) == before
    assert any('stopped' in message for message in app.messages)


# -- the same kinds: state left after an error -------------------------------------------------------------------------
@pytest.mark.gui
@pytest.mark.parametrize('kind', ['single', 'cylinder'])
def test_a_study_that_fails_leaves_no_drawn_result_and_no_finished_text(application, kind, monkeypatch):
    tk, app = application
    window = _open(tk, app, kind)
    window.run_optimizaion()
    assert window._opt_runned
    window._new_weld_study_delta.set(1.0)
    old._answers(monkeypatch, tk, True)
    monkeypatch.setattr(op, 'run_optmizataion', _fails)
    with pytest.raises(RuntimeError):
        window.run_weight_weld_study()
    assert not window._opt_results and not window._opt_runned
    window.draw_properties()
    assert 'finished' not in window._opt_actual_running_time.cget('text')
    assert 'failed' in window._opt_actual_running_time.cget('text')


# -- 5. the stress scaling factors of the cylinder window ---------------------------------------------------------------
@pytest.mark.gui
@pytest.mark.parametrize('algorithm', ['anysmart', 'scipy_de cylinder'])
def test_the_cylinder_search_uses_the_stress_scaling_factors(application, algorithm, monkeypatch):
    tk, app = application
    window = _open(tk, app, 'cylinder')  # one candidate: 30 -> 40 mm shell
    window._new_algorithm.set(algorithm)
    window._new_algorithm_random_trials.set(10)
    before = old._stresses(window._initial_cylinder_obj)
    results = {}
    for fup in (0.0, 0.5, 1.0):
        window._new_fup.set(fup)
        window._new_fdwn.set(0.0)
        window.run_optimizaion()
        assert window._opt_results[0] is not None
        results[fup] = old._stresses(window._opt_results[0])
    assert results[0.0] == pytest.approx(before, rel=1e-12)
    ratio = results[1.0][2] / before[2]  # torsion scales with the shell thickness
    assert ratio == pytest.approx(30 / 40)
    assert results[0.5][2] / before[2] == pytest.approx(30 / (30 + 0.5 * 10))


@pytest.mark.gui
@pytest.mark.parametrize('algorithm', ['anysmart', 'scipy_de cylinder'])
def test_the_cylinder_search_accepts_candidates_by_the_scaled_stresses(application, algorithm):
    """Loads that the thicker shell carries with the full stress reduction, and not without any."""
    tk, app = application
    window = _open(tk, app, 'cylinder')  # one candidate: 30 -> 40 mm shell
    window._new_algorithm.set(algorithm)
    window._new_algorithm_random_trials.set(10)
    window._new_fdwn.set(0.0)
    entries = [window._new_sasd, window._new_smsd, window._new_tTsd, window._new_tQsd]
    base = [entry.get() for entry in entries]
    scaled = {}
    for fup in (0.0, 1.0):
        window._new_fup.set(fup)
        window.run_optimizaion()
        scaled[fup] = window._opt_results[0]

    def passes(cylinder, factor):
        candidate = copy.deepcopy(cylinder)
        candidate.sasd, candidate.smsd = candidate.sasd * factor, candidate.smsd * factor
        candidate.tTsd, candidate.tQsd = candidate.tTsd * factor, candidate.tQsd * factor
        return candidate.get_utilization_factors(optimizing=True)[0]

    factor = next(factor for factor in (1.05 ** step for step in range(1, 200))
                  if passes(scaled[1.0], factor) and not passes(scaled[0.0], factor))
    for entry, value in zip(entries, base):
        entry.set(value * factor)
    found = {}
    for fup in (0.0, 1.0):
        window._new_fup.set(fup)
        window.run_optimizaion()
        found[fup] = window._opt_results[0] is not None
    assert found == {0.0: False, 1.0: True}


def test_the_factors_of_a_cylinder_candidate_default_to_the_full_ratio():
    """The main window makes a cylinder without factors; its stresses scale as before."""
    shape = (0.01, 2.0, 0.5, 0, 0, 0, 0)
    thicker = (0.02, 2.0, 0.5, 0, 0, 0, 0)
    stresses = [1.0, 2.0, 3.0, 4.0, 5.0]
    assert op.stress_scaling_cylinder(shape, thicker, stresses)[2] == 1.5
    assert op.stress_scaling_cylinder(shape, thicker, stresses, fup=0)[2] == 3.0
    assert op.stress_scaling_cylinder(thicker, shape, stresses, fdwn=0)[2] == 3.0
