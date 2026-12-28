"""Findings of the third review of the old optimiser faults (FINAL-r3 of review-asof), 2026-12-28."""
import copy
import math

import numpy as np
import pytest

from anystruct import optimize as op
from anystruct import solver_feedback
from tests import test_review_of1_20261228 as of1
from tests import test_review_of2_20261228 as of2
from tests import test_review_r3_20261228 as r3
from tests import test_review_r4_20261228 as r4

application = r4.application


# -- 1. a run takes one snapshot of its inputs: edits and selection during it change nothing --------------------------
def _variables(value, depth=0):
    import tkinter as tk
    if isinstance(value, tk.Variable):
        yield value
    elif depth < 4 and isinstance(value, (list, tuple, dict)):
        for item in (value.values() if isinstance(value, dict) else value):
            yield from _variables(item, depth + 1)


def _change_everything(window, app):
    """As a user can during a solve: every entry of the window, the main selectors and the line selection."""
    import tkinter as tk
    found = [var for value in vars(window).values() for var in _variables(value)]
    for var in found + [app._new_material_factor, app._new_buckling_method]:
        try:
            if isinstance(var, tk.BooleanVar):
                var.set(not var.get())
            elif isinstance(var, tk.StringVar):
                var.set('changed')
            else:
                var.set(var.get() + 1)
        except tk.TclError:
            pass
    lines = getattr(window, '_active_lines', None)
    if lines:
        del lines[0]
    if getattr(window, '_active_points', None):
        window._active_points = ['point2', 'point3', 'point7', 'point6']
    app._active_line = 'line1'


def _window(tk, app, kind, monkeypatch, tmp_path):
    """(window, start) of a run of each kind, with small bounds."""
    monkeypatch.setattr(tk.messagebox, 'askyesno', lambda *args, **kwargs: True)
    what = kind.split('-')[1]
    if kind.startswith('single'):
        window = r4._single_window(tk, app, 'line3', r4.PRESCRIPTIVE, True)
        r4._set_bounds(window, 28)
    elif kind.startswith('cylinder'):
        r4._cylinder_line(app, of1.DOMAIN)
        window = r4._cylinder_window(tk, app, True)
        r4._single_candidate(window, 40)
    elif kind.startswith('multiple'):
        window = r4._multiple(tk, app, ['line4', 'line3'], r4.PRESCRIPTIVE, True, what == 'harmonised')
    else:
        from anystruct import optimize_geometry
        monkeypatch.chdir(tmp_path)
        window = optimize_geometry.CreateOptGeoWindow(tk.Toplevel(app._parent), app)
        window._show_weight_figure = lambda *args: None
        window._active_points = ['point1', 'point4', 'point8', 'point5']
        r3._no_buckling(window)
        r3._set_bounds(window, 24)
        window._new_opt_span_min.set(3)
        window._new_opt_span_max.set(4)
        window._new_harmonize_spacing.set(True)
        window._new_spacing_upper.set(window._new_spacing_lower.get() + 2 * window._new_delta_spacing.get())
    window._new_processes.set(1)
    if what == 'cost':
        return window, lambda: window.run_cost_study({'steel': 1.0, 'weld': 1.0})
    if what == 'weld':
        window._new_weld_study_delta.set(0.5)
        return window, window.run_weight_weld_study
    return window, window.run_optimizaion


RUNS = ['single-run', 'single-cost', 'single-weld', 'cylinder-run', 'cylinder-cost', 'cylinder-weld',
        'multiple-run', 'multiple-harmonised', 'span-run']


def _record(tk, app, kind, change, monkeypatch, tmp_path):
    window, start = _window(tk, app, kind, monkeypatch, tmp_path)
    window._show_cost_study_report = window._show_weight_weld_study_results = lambda *args: None
    calls, original = [], op.run_optmizataion

    def solve(*args, **kwargs):
        calls.append(repr(solver_feedback._plain([args, kwargs])))
        if len(calls) == 1 and change:
            window._frame.after(0, lambda: _change_everything(window, app))
        return original(*args, **kwargs)

    monkeypatch.setattr(op, 'run_optmizataion', solve)
    start()
    monkeypatch.setattr(op, 'run_optmizataion', original)
    results = getattr(window, '_opt_results', None) or {}
    stored = [getattr(window, '_made_for', None), getattr(window, '_searched_with', None),
              getattr(results[0], 'run_record', None) if isinstance(results, (list, tuple)) else sorted(results)]
    window._frame.destroy()
    return calls, repr(solver_feedback._plain(stored))


@pytest.mark.gui
@pytest.mark.parametrize('kind', RUNS)
def test_edits_and_selection_during_a_run_change_nothing(application, kind, monkeypatch, tmp_path):
    tk, app = application
    selected = app._new_material_factor.get(), app._new_buckling_method.get(), app._active_line
    if kind.startswith(('single', 'cylinder')):  # the windows take these from the main window
        app._new_buckling_method.set(r4.PRESCRIPTIVE)
    if kind.startswith('cylinder'):
        r4._cylinder_line(app, of1.DOMAIN)
    wanted = _record(tk, app, kind, False, monkeypatch, tmp_path)
    app._new_material_factor.set(selected[0])
    got = _record(tk, app, kind, True, monkeypatch, tmp_path)
    assert len(wanted[0]) >= 1
    assert got == wanted


# -- 2. heavy ring frames are counted with their own pitch ------------------------------------------------------------
DENSITY = 7850


def _hand_weight(cylinder):
    """
    Weight [kg] counted by hand. Ring stiffeners and frames: length / pitch of each (not rounded, no extra ring at the
    ends), with the pitch of the heavy frames being the length between girders, or the shell length L if none is given.
    """
    shell = cylinder.ShellObj
    if cylinder.geometry == 9:
        length = math.hypot(shell.cone_length, shell.cone_r2 - shell.cone_r1)
        radius = (shell.cone_r1 + shell.cone_r2) / 2
        ring_pitch = frame_pitch = shell.cone_equivalent_length()
    else:
        length, radius = shell.tot_cyl_length, shell.radius
        ring_pitch, frame_pitch = shell.dist_between_rings, shell.length_of_shell
    frame_pitch = cylinder.length_between_girders or frame_pitch

    def ring(part):
        hw, tw, b, tf = (getattr(part, name) / 1000 for name in ('hw', 'tw', 'b', 'tf'))
        return math.pi * (radius ** 2 - (radius - hw) ** 2) * tw + 2 * math.pi * (radius - hw) * b * tf

    volume = 2 * math.pi * radius * shell.thk * length
    part = cylinder.LongStfObj
    if part is not None:
        area = (part.hw * part.tw + part.b * part.tf) / 1e6
        volume += 2 * math.pi * radius / (part.spacing / 1000) * area * length
    if cylinder.RingStfObj is not None:
        volume += length / ring_pitch * ring(cylinder.RingStfObj)
    if cylinder.RingFrameObj is not None:
        volume += length / frame_pitch * ring(cylinder.RingFrameObj)
    return volume * DENSITY


def _kind(tk, app, domain, pitch=2500):
    for part in ('stf', 'frame'):
        getattr(app, f'_new_shell_ring_{part}_hw').set(500)
        getattr(app, f'_new_shell_ring_{part}_tw').set(30)
    app._new_shell_ring_frame_length_between_girders.set(pitch)
    app._new_shell_dist_rings.set(5000)
    app._new_shell_length.set(5000)
    app._new_shell_tot_length.set(20000)
    r4._cylinder_line(app, domain)
    return app._line_to_struc['line3'][5]


@pytest.mark.gui
@pytest.mark.parametrize('domain', of2.KINDS)
def test_the_weight_of_every_cylinder_kind_is_that_of_a_hand_count(application, domain):
    tk, app = application
    cylinder = _kind(tk, app, domain)
    assert op.calc_weight_cylinder(op.cylinder_x(cylinder)) == pytest.approx(_hand_weight(cylinder), rel=1e-12)
    cylinder.length_between_girders = None  # not given: the shell length L
    assert op.calc_weight_cylinder(op.cylinder_x(cylinder)) == pytest.approx(_hand_weight(cylinder), rel=1e-12)


ORTHOGONAL = 'Orthogonally Stiffened shell (Force input)'


@pytest.mark.gui
def test_the_weld_of_the_heavy_frames_is_counted_with_their_pitch(application):
    tk, app = application
    cylinder = _kind(tk, app, ORTHOGONAL)
    length = {}
    for pitch in (2.5, 5.0):
        cylinder.length_between_girders = pitch
        length[pitch] = op.calc_weld_length_cylinder(op.cylinder_x(cylinder))
    # 4 more frames at 2.5 m than at 5 m in 20 m, each two weld lines around the shell
    assert length[2.5] - length[5.0] == pytest.approx(4 * 2 * 2 * math.pi * cylinder.ShellObj.radius, rel=1e-12)


@pytest.mark.gui
@pytest.mark.parametrize('algorithm', ['anysmart cylinder', 'scipy_de cylinder'])
def test_the_search_weighs_the_heavy_frames_with_their_pitch(application, algorithm, monkeypatch):
    tk, app = application
    _kind(tk, app, ORTHOGONAL)
    window = r4._cylinder_window(tk, app, True)
    of2._one_candidate(window, 40)
    window._new_algorithm.set(algorithm)
    window._new_algorithm_random_trials.set(20)
    for entry in (window._new_sasd, window._new_smsd, window._new_tTsd, window._new_tQsd, window._new_shsd,
                  window._new_design_pressure):
        entry.set(entry.get() * 0.5)
    pitches, original = [], op.calc_weight_cylinder

    def weigh(x):
        if sum(x[3][2:6]) != 0:
            pitches.append(x[3][0])
        return original(x)

    monkeypatch.setattr(op, 'calc_weight_cylinder', weigh)
    window.run_optimizaion()
    assert pitches and set(pitches) == {2.5}


# -- 3. floating point noise is no change -----------------------------------------------------------------------------
@pytest.mark.gui
def test_return_is_not_refused_by_floating_point_noise(application, monkeypatch):
    tk, app = application
    stress = of2._structure(app).Plate
    stress._sigma_x1 = 101.7
    window = of2._searched(tk, app)
    stress._sigma_x1 = float(np.nextafter(101.7, 200))
    assert of2._returns(tk, app, window, monkeypatch)


@pytest.mark.parametrize('first, second, same', [
    (101.7, 101.7 * (1 + 5e-10), True), (101.7, 101.7 * (1 + 5e-9), False), (0.0, 5e-10, True), (0.0, 5e-9, False),
    (float('nan'), float('nan'), True), (float('inf'), float('inf'), True), (float('inf'), 1e308, False),
    ([1.0, 'a'], [1.0, 'b'], False), ([('a', 1.0)], [('a', 1.0), ('b', 1.0)], False), (True, 1.0, False),
    (None, 0.0, False)])
def test_what_counts_as_unchanged(first, second, same):
    assert solver_feedback.same_state(first, second) is same
    assert solver_feedback.same_state(second, first) is same


# -- 4. another material factor or method in the main window is asked about ------------------------------------------
def _asked(tk, window, monkeypatch, answer):
    questions = []

    def ask(*args, **kwargs):
        questions.append(kwargs.get('message', ''))
        return answer

    monkeypatch.setattr(tk.messagebox, 'askyesno', ask)
    window.save_and_close()
    return questions


CHANGES = {'material factor': lambda app: app._new_material_factor.set(2.0),
           'method': lambda app: app._new_buckling_method.set(r4.SEMI)}


@pytest.mark.gui
@pytest.mark.parametrize('what', CHANGES)
@pytest.mark.parametrize('multiple', [False, True], ids=['single', 'multiple'])
def test_return_asks_after_another_choice_in_the_main_window(application, what, multiple, monkeypatch):
    tk, app = application
    if multiple:
        window = r4._multiple(tk, app, ['line3'], r4.PRESCRIPTIVE, True, False)
        window._new_processes.set(1)
        window.run_optimizaion()
    else:
        window = of2._searched(tk, app)
    CHANGES[what](app)
    before = r4._model(app)
    questions = _asked(tk, window, monkeypatch, False)
    assert len(questions) == 1 and window._frame.winfo_exists() and r4._model(app) == before
    question = questions[0]
    assert 'usage factor' in question and ('2' if what == 'material factor' else 'SemiAnalytical') in question
    assert 'not available' not in question, question
    assert len(_asked(tk, window, monkeypatch, True)) == 1
    assert not window._frame.winfo_exists() and r4._model(app) != before


@pytest.mark.gui
def test_the_usage_factor_of_the_question_is_that_of_the_main_window_after_return(application, monkeypatch):
    tk, app = application
    window = of2._searched(tk, app)
    app._new_material_factor.set(2.0)
    question = _asked(tk, window, monkeypatch, True)[0]
    line = app._line_to_struc['line3'][0]
    for part in (line.Plate, line.Stiffener):
        part.mat_factor = 2.0
    line.need_recalc = True
    state = app.get_color_and_calc_state(current_line='line3', active_line_only=True)
    assert f"usage factor {state['utilization']['line3']['active buckling']:.3f}" in question


@pytest.mark.gui
def test_return_asks_nothing_with_the_same_choice(application, monkeypatch):
    tk, app = application
    window = of2._searched(tk, app)
    assert not _asked(tk, window, monkeypatch, False)


# -- 5. closing a window leaves no callback queued ---------------------------------------------------------------------
def _queued(app):
    interpreter = app._parent.tk
    names = []
    for identifier in interpreter.splitlist(interpreter.call('after', 'info')):
        names.append(str(interpreter.splitlist(interpreter.call('after', 'info', identifier))[0]))
    return [name for name in names if 'update_running_time' in name or name.endswith('poll')]


@pytest.mark.gui
@pytest.mark.parametrize('kind', ['single-run', 'cylinder-run', 'multiple-run', 'span-run'])
def test_closing_a_window_leaves_no_callback_queued(application, kind, monkeypatch, tmp_path):
    tk, app = application
    if kind == 'single-run':
        app._new_buckling_method.set(r4.PRESCRIPTIVE)
    window, _ = _window(tk, app, kind, monkeypatch, tmp_path)
    window.schedule_running_time_update()
    solver_feedback.run_in_background(window._frame, lambda: None, lambda result: None)
    assert len(_queued(app)) >= 2
    window._frame.destroy()
    assert not _queued(app)


# -- 6. the study test notices a wrong cost: see test_review_of2_20261228 ----------------------------------------------
