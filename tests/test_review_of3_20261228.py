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


# -- 1. during a run no window takes input; all windows work after it ------------------------------------------------
def _user(app, window, other):
    """
    What a user can do while the application handles events: clicks, keys, shortcuts and the wheel on the visible
    windows, as Tk events. Returns what the user sees and what is stored.
    """
    canvas, point = app._main_canvas, app.get_point_canvas_coord
    middle = [round((a + b) / 2) for a, b in zip(*(point(f'point{number}') for number in app._line_dict['line1']))]
    canvas.winfo_pointerx = lambda: canvas.winfo_rootx() + middle[0]  # button_1_click asks for the pointer itself
    canvas.winfo_pointery = lambda: canvas.winfo_rooty() + middle[1]

    def click(widget, x=5, y=5):
        widget.event_generate('<Enter>', x=x, y=y)
        widget.event_generate('<Button-1>', x=x, y=y)
        widget.event_generate('<ButtonRelease-1>', x=x, y=y)
        app._parent.update()

    click(canvas, *middle)
    canvas.event_generate('<MouseWheel>', delta=120, x=5, y=5)
    for entry in (_first_entry(window._frame), _first_entry(other._frame), app._ent_mat_factor):
        click(entry)
        entry.event_generate('<Key-7>')
    app._parent.event_generate('<Control-a>')
    app._parent.event_generate('<Control-s>')  # adds the structure of the line with the factor typed
    app._parent.update()
    return _seen(app, window, other)


def _first_entry(widget):
    import tkinter as tk
    for child in widget.winfo_children():
        if isinstance(child, tk.Entry) and str(child.cget('state')) == 'normal' and child.winfo_viewable():
            return child


def _seen(app, window, other):
    return dict(window=_first_entry(window._frame).get(), other=_first_entry(other._frame).get(),
                factor=app._ent_mat_factor.get(), line=app._active_line, messages=len(app.messages),
                scale=app._canvas_scale, stored=repr(r4._model(app)))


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


def _record(tk, app, kind, busy, monkeypatch, tmp_path):
    """The solver calls and the stored results of a run, and what is seen before, during (if busy) and after it."""
    window, start = _window(tk, app, kind, monkeypatch, tmp_path)
    window._show_cost_study_report = window._show_weight_weld_study_results = lambda *args: None
    other = r4._multiple(tk, app, ['line3'], r4.PRESCRIPTIVE, True, False)
    app._parent.update()
    window._frame.grab_set()
    _first_entry(window._frame).focus_force()
    app._parent.update()
    calls, seen, original = [], [_seen(app, window, other)], op.run_optmizataion

    def solve(*args, **kwargs):
        calls.append(repr(solver_feedback._plain([args, kwargs])))
        if busy:
            seen.append(_user(app, window, other))
        return original(*args, **kwargs)

    held = str(app._parent.grab_current()), str(app._parent.focus_get())
    monkeypatch.setattr(op, 'run_optmizataion', solve)
    start()
    monkeypatch.setattr(op, 'run_optmizataion', original)
    app._parent.update()
    assert (str(app._parent.grab_current()), str(app._parent.focus_get())) == held
    results = getattr(window, '_opt_results', None) or {}
    stored = [getattr(window, '_made_for', None), getattr(window, '_searched_with', None),
              getattr(results[0], 'run_record', None) if isinstance(results, (list, tuple)) else sorted(results)]
    stored = repr(solver_feedback._plain(stored))
    seen.append(_seen(app, window, other))
    return window, other, calls, stored, seen


@pytest.mark.gui
@pytest.mark.parametrize('kind', RUNS)
def test_no_input_gets_through_during_a_run_and_all_does_after_it(application, kind, monkeypatch, tmp_path):
    tk, app = application
    app._parent.geometry('1400x900+0+0')
    app._parent.deiconify()
    app._tabControl.select(app._tab_prop)
    app._parent.update()
    selected = app._new_material_factor.get(), app._new_buckling_method.get(), app._active_line
    if kind.startswith(('single', 'cylinder')):  # the windows take these from the main window
        app._new_buckling_method.set(r4.PRESCRIPTIVE)
    if kind.startswith('cylinder'):
        r4._cylinder_line(app, of1.DOMAIN)
    window, other, *wanted, _ = _record(tk, app, kind, False, monkeypatch, tmp_path)
    window._frame.destroy()
    other._frame.destroy()
    app._new_material_factor.set(selected[0])
    window, other, *got, seen = _record(tk, app, kind, True, monkeypatch, tmp_path)
    assert len(got[0]) >= 1 and len(seen) == len(got[0]) + 2
    assert all(item == seen[0] for item in seen)
    assert got == wanted
    window._frame.grab_release()  # which the window itself has
    app._parent.update()
    after = _user(app, window, other)
    # The factor typed is in what is stored; its entry shows the line again after that.
    assert not [name for name in after if name != 'factor' and after[name] == seen[0][name]]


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


# -- 7. forces and stresses of a cone ----------------------------------------------------------------------------------
def _converter_case(conical, stresses):
    from anystruct import helper
    from anybuckling.api import CylStru
    from anystruct import calc_structure

    common = dict(geometry=1, shell_t=20.0, shell_radius=5000.0, shell_spacing=3000.0, hw=0, tw=0, b=0, tf=0,
                  CylinderAndCurvedPlate=calc_structure.CylinderAndCurvedPlate, conical=conical, psd=0,
                  cone_r1=5000.0 if conical else 0, cone_r2=6000.0 if conical else 0, cone_alpha=0,
                  shell_lenght_l=3000.0 if conical else 0)
    return helper.helper_cylinder_stress_to_force_to_stress(stresses=stresses, **common)


def test_cone_bending_and_torsion_have_the_right_unit():
    # r 5000 mm, t 20 mm, 10 MPa: M = 10 pi r^2 t = 15 708 kNm, T = 2 M
    forces = _converter_case(True, (0, 10, 10, 0, 0))
    moment = 10 * math.pi * 5000 ** 2 * 20 / 1e6
    assert moment == pytest.approx(15708, rel=1e-4)
    assert forces[1] == pytest.approx(moment, rel=1e-12) and forces[3] == pytest.approx(2 * moment, rel=1e-12)
    from anystruct import helper, calc_structure
    stresses = helper.helper_cylinder_stress_to_force_to_stress(
        forces=(0, moment, 0, 2 * moment, 0, 0), geometry=1, shell_t=20.0, shell_radius=5000.0, shell_spacing=3000.0,
        CylinderAndCurvedPlate=calc_structure.CylinderAndCurvedPlate, conical=True, cone_r1=5000.0, cone_r2=6000.0,
        shell_lenght_l=3000.0)
    assert stresses[1] == pytest.approx(10, rel=1e-12) and stresses[2] == pytest.approx(10, rel=1e-12)


def test_the_converter_agrees_with_anybuckling_bit_by_bit():
    upstream = pytest.importorskip('anybuckling.conversions').helper_cylinder_stress_to_force_to_stress
    if 'length_unit' not in upstream.__code__.co_varnames:
        pytest.skip('this ANYbuckling has the unit fault of cones')
    from anystruct import helper, calc_structure

    draw = np.random.default_rng(20261228)
    for case in range(1000):
        conical = bool(case % 2)
        r1, r2 = sorted(np.exp(draw.uniform(np.log(20), np.log(20000), 2)))
        arguments = dict(
            geometry=int(draw.integers(1, 9)), shell_t=draw.uniform(5, 60),
            shell_radius=r1 if case % 6 != 5 or not conical else 0, shell_spacing=draw.uniform(300, 5000),
            hw=draw.uniform(100, 500), tw=draw.uniform(8, 20), b=draw.uniform(0, 200),
            tf=draw.uniform(0, 30), CylinderAndCurvedPlate=calc_structure.CylinderAndCurvedPlate,
            conical=conical, psd=draw.uniform(-1, 1), cone_r1=r1 if conical else 0, cone_r2=r2 if conical else 0,
            cone_alpha=draw.uniform(0, 45) if conical else 0, shell_lenght_l=draw.uniform(1000, 9000))
        values = list(draw.uniform(-200, 200, 6))
        for given in (dict(forces=values[:6 if conical else 4]), dict(stresses=values[:5])):
            assert helper.helper_cylinder_stress_to_force_to_stress(**given, **arguments) == \
                upstream(**given, **arguments, length_unit='mm'), (case, given, arguments)


@pytest.mark.gui
@pytest.mark.parametrize('saved_as', ['force input', 'stress input'])
def test_selecting_a_cone_shows_the_forces_it_holds(application, saved_as):
    tk, app = application
    r4._cylinder_line(app, of2.CONES[0])
    cone = app._line_to_struc['line3'][5]
    moment = cone.get_main_properties()['cone M1sd'][0]
    if saved_as == 'force input':  # as the faulty conversion saved it: stresses 1000 times too small
        cone.smsd, cone.tTsd = cone.smsd / 1000, cone.tTsd / 1000
    app._new_shell_Msd.set(1)
    app.set_selected_variables('line3')
    app._sync_selected_cylinder_force_stress_entries()
    assert app._new_shell_Msd.get() == pytest.approx(moment, rel=1e-9)
