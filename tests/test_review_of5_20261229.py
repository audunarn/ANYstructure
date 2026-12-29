"""Findings of the fifth review of the old optimiser faults (FINAL-r5 of review-asof), 2026-12-29."""
import time

import pytest

from anystruct import solver_feedback
from tests import test_review_of3_20261228 as of3
from tests import test_review_r4_20261228 as r4

application = r4.application
MESSAGE = 'You can only select one buckling type'


def _wait(app):
    """Let the event loop run past the 500 ms of the running-time estimate."""
    time.sleep(0.6)
    app._parent.update()


def _ticks(window):
    semi = getattr(window, '_new_check_semi_analytical_buckling', None) or window._new_check_buckling_semi_analytical
    return window._new_check_buckling.get(), semi.get()


def _tick_both(window):
    semi = getattr(window, '_new_check_semi_analytical_buckling', None) or window._new_check_buckling_semi_analytical
    window._new_check_buckling.set(False)
    semi.set(True)
    window._new_check_buckling.set(True)  # not traced by every window, so both can be ticked for a moment
    window.schedule_running_time_update()  # as an edited bound does: the estimate is due within 500 ms


def _slow_solves(monkeypatch, app, observe):
    """Each solve of a search takes 600 ms; observe() is seen after the events of that time."""
    original, seen = solver_feedback.solve_unless_closed, []

    def solve_unless_closed(window, solve, *args, **kwargs):
        def slow(*args, **kwargs):
            time.sleep(0.6)
            return solve(*args, **kwargs)

        result = original(window, slow, *args, **kwargs)
        seen.append((observe(), sum(MESSAGE in message for message in app.messages)))
        return result

    monkeypatch.setattr(solver_feedback, 'solve_unless_closed', solve_unless_closed)
    return seen


def _estimated_once(app, window):
    """After the search: both ticks are cleared with one message."""
    _wait(app)
    assert sum(MESSAGE in message for message in app.messages) == 1
    assert _ticks(window) == (False, False)


# -- 1. the running-time estimate never runs during a search -----------------------------------------------------------
@pytest.mark.gui
def test_harmonising_keeps_the_checks_of_the_click(application, monkeypatch):
    tk, app = application
    for part in (app._line_to_struc['line4'][0].Plate, app._line_to_struc['line4'][0].Stiffener):
        for name in r4.STRESSES:
            setattr(part, name, 320 if name in ('sigma_x1', 'sigma_x2') else 0)
    window = r4._multiple(tk, app, ['line3', 'line4'], r4.PRESCRIPTIVE, True, True, plate_thk=12)
    window._new_pl_thk_upper.set(28)
    window._new_delta_pl_thk.set(16)
    _wait(app)  # the estimates of the setting up
    del app.messages[:]
    _tick_both(window)
    seen = _slow_solves(monkeypatch, app, lambda: _ticks(window))
    harmonise, at_harmonising = window.opt_harmonizer_historic, []

    def harmonised():
        _wait(app)
        at_harmonising.append(_ticks(window))
        return harmonise()

    window.opt_harmonizer_historic = harmonised
    window.run_optimizaion()
    assert seen and all(item == ((True, True), 0) for item in seen), seen
    assert at_harmonising == [(True, True)]
    # line4 with 28 mm fails SemiAnalytical: no harmonised result
    assert [window._opt_results[line][0] for line in ('line3', 'line4')] == [None, None]
    _estimated_once(app, window)


@pytest.mark.gui
def test_every_pass_of_a_weight_weld_study_has_the_checks_of_the_click(application, monkeypatch):
    tk, app = application
    window = r4._single_window(tk, app, 'line3', r4.PRESCRIPTIVE, True)
    r4._set_bounds(window, 14)
    window._new_weld_study_delta.set(0.5)
    rows = []
    window._show_weight_weld_study_results = rows.extend
    monkeypatch.setattr(tk.messagebox, 'askyesno', lambda *args, **kwargs: True)
    _wait(app)
    del app.messages[:]
    _tick_both(window)
    seen = _slow_solves(monkeypatch, app, lambda: _ticks(window))
    window.run_weight_weld_study()
    assert len(seen) == 3 and all(item == ((True, True), 0) for item in seen), seen
    assert [row['status'] for row in rows] == ['No result'] * 3
    _estimated_once(app, window)


@pytest.mark.gui
@pytest.mark.parametrize('kind', ['single-run', 'single-cost', 'multiple-run', 'span-run'])
def test_no_estimate_during_a_run(application, kind, monkeypatch, tmp_path):
    tk, app = application
    window, start = of3._window(tk, app, kind, monkeypatch, tmp_path)
    window._show_cost_study_report = lambda *args: None
    if kind == 'span-run':
        for end in ('upper', 'lower'):  # thick enough for both checks: without a result this window raises
            for name, value in (('pl_thk', 40), ('web_h', 500), ('web_thk', 20), ('fl_w', 200), ('fl_thk', 30)):
                getattr(window, f'_new_{name}_{end}').set(value)
    _wait(app)
    del app.messages[:]
    _tick_both(window)
    seen = _slow_solves(monkeypatch, app, lambda: _ticks(window))
    start()
    assert seen and all(item == ((True, True), 0) for item in seen), seen
    _estimated_once(app, window)


@pytest.mark.gui
@pytest.mark.parametrize('kind', ['cylinder-run', 'cylinder-weld'])
def test_no_estimate_during_a_cylinder_run(application, kind, monkeypatch, tmp_path):
    """The estimate of this window only writes its label."""
    tk, app = application
    window, start = of3._window(tk, app, kind, monkeypatch, tmp_path)
    window._show_weight_weld_study_results = lambda *args: None
    _wait(app)
    window._runnig_time_label.config(text='before')
    window.schedule_running_time_update()
    seen = _slow_solves(monkeypatch, app, lambda: window._runnig_time_label.cget('text'))
    start()
    assert seen and all(item[0] == 'before' for item in seen), seen
    _wait(app)
    assert window._runnig_time_label.cget('text') != 'before'


@pytest.mark.gui
def test_the_estimate_of_another_window_waits_for_the_search(application, monkeypatch):
    tk, app = application
    other = r4._multiple(tk, app, ['line3'], r4.PRESCRIPTIVE, True, False)
    window = r4._single_window(tk, app, 'line4', r4.PRESCRIPTIVE, True)
    r4._set_bounds(window, 28)
    _wait(app)
    del app.messages[:]
    _tick_both(other)
    seen = _slow_solves(monkeypatch, app, lambda: _ticks(other))
    window.run_optimizaion()
    assert seen and all(item == ((True, True), 0) for item in seen), seen
    _estimated_once(app, other)


@pytest.mark.gui
@pytest.mark.parametrize('ending', ['error', 'closed'])
def test_after_a_search_that_did_not_finish(application, ending, monkeypatch):
    tk, app = application
    window = r4._single_window(tk, app, 'line3', r4.PRESCRIPTIVE, True)
    r4._set_bounds(window, 28)
    _wait(app)
    del app.messages[:]
    estimates = []
    get_running_time = window.get_running_time
    window.get_running_time = lambda: (estimates.append(1), get_running_time())[1]
    _tick_both(window)
    del estimates[:]  # ticking estimates at once

    def solve_unless_closed(*args, **kwargs):
        _wait(app)
        assert not estimates
        if ending == 'closed':
            window._frame.destroy()
            raise solver_feedback.WindowClosed
        raise RuntimeError('solver')

    monkeypatch.setattr(solver_feedback, 'solve_unless_closed', solve_unless_closed)
    if ending == 'closed':
        window.run_optimizaion()
        _wait(app)
        assert not estimates
    else:
        with pytest.raises(RuntimeError):
            window.run_optimizaion()
        _estimated_once(app, window)


# -- 2. the web-to-flange weld of ring stiffeners and frames is at the flange radius ------------------------------------
def test_the_web_to_flange_weld_of_rings_is_at_the_flange_radius():
    # Shell r 3 m, 12 m long; 6 ring stiffeners (pitch 2 m), no frames: T, web 0.5 m. No longitudinals.
    # Web to shell: 6 * 2 pi 3.0 * 2 lines = 226.195 m; web to flange: 6 * 2 pi 2.5 * 2 = 188.496 m.
    import math
    from anystruct import optimize as op

    x = [[0.02, 3.0, 2.0, 0.0, 12.0, 0, 0, 0], [0.0] * 8,
         [0.0, 0, 0.5, 0.01, 0.1, 0.01, 0, 0], [0.0] * 8]
    assert op.calc_weld_length_cylinder(x) == pytest.approx(6 * 2 * math.pi * 3.0 * 2, rel=1e-12)
    assert op.calc_weld_length_cylinder(x, include_web_to_flange=True) == pytest.approx(414.690, abs=1e-3)
