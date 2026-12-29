"""Findings of the fourth review of the old optimiser faults (FINAL-r4 of review-asof), 2026-12-29."""
import copy
import math

import numpy as np
import pytest

from anystruct import helper
from anystruct import optimize as op
from anystruct.calc_structure import CylinderAndCurvedPlate
from tests import test_cone_unit_fault_20261228 as cones
from tests import test_review_of3_20261228 as of3
from tests import test_review_r4_20261228 as r4

application = r4.application
FORCE, STRESS = cones.FORCE, cones.STRESS


@pytest.fixture(autouse=True)
def no_unexpected_question(monkeypatch):
    tk = pytest.importorskip('tkinter')
    from tkinter import messagebox  # noqa: F401  the module the questions use

    def unexpected(*args, **kwargs):
        raise AssertionError('unexpected question: ' + str(kwargs.get('message')))

    monkeypatch.setattr(tk.messagebox, 'askyesnocancel', unexpected)  # a real dialog would wait for ever


# -- 1. the conversion takes mm and MPa, whatever the radius -----------------------------------------------------------
def _convert(r1, thk, conical=False, r2=0.0, angle=0.0, psd=0.0, **given):
    return helper.helper_cylinder_stress_to_force_to_stress(
        geometry=9 if conical else 1, shell_t=thk, shell_radius=r1, shell_spacing=1000.0, conical=conical, psd=psd,
        cone_r1=r1, cone_r2=r2, cone_alpha=angle, shell_lenght_l=1000.0,
        CylinderAndCurvedPlate=CylinderAndCurvedPlate, **given)


RADII = [20.0, 75.0, 99.9, 100.1, 500.0, 5000.0, 20000.0]


@pytest.mark.parametrize('radius', RADII)
def test_cylinder_stresses_are_those_of_a_hand_calculation(radius):
    # A thin ring section: A = 2 pi r t, I = pi ((r + t/2)^4 - (r - t/2)^4) / 4. N [kN] 1e3 and M, T [kNm] 1e6 to N, mm.
    thk = radius / 50
    N, M, T, Q = -15.0, -15.0, 7.5, 3.0
    inertia = math.pi * ((radius + thk / 2) ** 4 - (radius - thk / 2) ** 4) / 4
    stresses = _convert(radius, thk, forces=(N, M, T, Q))
    assert stresses[:4] == pytest.approx((
        N * 1e3 / (2 * math.pi * radius * thk), M * 1e6 * (radius + thk / 2) / inertia,
        T * 1e6 / (2 * math.pi * radius ** 2 * thk), Q * 1e3 / (math.pi * radius * thk)), rel=1e-3)
    assert _convert(radius, thk, stresses=stresses)[:4] == pytest.approx((N, M, T, Q), rel=1e-12)


@pytest.mark.parametrize('r1, r2', [(r, 1.5 * r) for r in RADII] + [(60.0, 400.0)])
def test_cone_stresses_are_those_of_a_hand_calculation(r1, r2):
    # at the small end, with the thickness te = t cos(alpha); a pressure p [MPa] gives p r / 2 te and p r / te
    thk, angle, p = r1 / 50, 20.0, -0.05
    N, M1, M2, T, Q1, Q2 = -15.0, 12.0, 9.0, 7.5, 3.0, 4.0
    te = thk * math.cos(math.radians(angle))
    stresses = _convert(r1, thk, True, r2, angle, p, forces=(N, M1, M2, T, Q1, Q2))
    assert stresses == pytest.approx((
        N * 1e3 / (2 * math.pi * r1 * te) + p * r1 / (2 * te), 15 * 1e6 / (math.pi * r1 ** 2 * te),
        T * 1e6 / (2 * math.pi * r1 ** 2 * te), 5 * 1e3 / (math.pi * r1 * te), p * r1 / te), rel=1e-12)
    assert _convert(r1, thk, True, r2, angle, p, stresses=stresses)[:6] == \
        pytest.approx((N, 15.0, 0, T, 5.0, 0), rel=1e-12)


@pytest.mark.gui
def test_a_small_cylinder_in_the_main_window_has_the_stresses_of_its_moments(application):
    tk, app = application
    app._active_line, app._line_is_active = 'line3', True
    app.set_selected_variables('line3')
    app._new_calculation_domain.set('Unstiffened shell (Force input)')
    app._new_shell_stress_or_force.set(1)
    for name, value in (('Nsd', 0), ('Msd', -15), ('Tsd', 7.5), ('Qsd', 0), ('psd', 0), ('shsd', 0), ('thk', 2),
                        ('radius', 75), ('dist_rings', 500), ('length', 500), ('tot_length', 500)):
        getattr(app, f'_new_shell_{name}').set(value)
    app.new_structure()
    cylinder = app._line_to_struc['line3'][5]
    assert cylinder.smsd == pytest.approx(-15e3 / (math.pi * 0.075 ** 2 * 0.002), rel=0.02)
    assert cylinder.tTsd == pytest.approx(7.5e3 / (2 * math.pi * 0.075 ** 2 * 0.002), rel=1e-6)
    assert cylinder.get_utilization_factors()['Unstiffened shell'] > 1  # 424 MPa bending


# -- 2. the loads of a cone saved with the unit fault are asked about until the choice, whatever is edited ------------
LOADS = ('smsd', 'tTsd', 'Msd', 'M2sd', 'Tsd')


def _select(app, line):
    """As a click on the line."""
    app._active_line, app._line_is_active = line, True
    if line in app._line_to_struc:
        app.set_selected_variables(line)
        app.cylinder_gui_mods()
    app.update_frame()


def _old_cone_in_the_fields(app, kind, tmp_path, monkeypatch, bare='line4'):
    """An old file with a cone on line3 is opened and the line selected, then a line without a structure."""
    cones._open(app, cones._old_file(app, kind, tmp_path, monkeypatch))
    app._line_to_struc.pop(bare)
    _select(app, 'line3')
    _select(app, bare)


def _fields(app):
    return {name: getattr(app, '_new_shell_' + name).get() for name in LOADS}


EDITS = {'nothing': {}, 'torque': {'Tsd': 170000}, 'stress': {'smsd': -3.0}, 'radius': {'cone_r1': 1800},
         'thickness': {'thk': 25}, 'most': {'cone_r1': 1800, 'Msd': 12, 'M2sd': 3, 'Tsd': 7, 'tTsd': 1.5}}


@pytest.mark.gui
@pytest.mark.parametrize('edit', EDITS)
def test_an_old_cone_in_the_fields_is_asked_about_after_any_edit(application, edit, tmp_path, monkeypatch):
    tk, app = application
    _old_cone_in_the_fields(app, FORCE, tmp_path, monkeypatch)
    for mode in (FORCE, STRESS):
        for choice in (None, 'forces', 'stresses'):
            app._line_to_struc.pop('line4', None)
            _select(app, 'line3')
            _select(app, 'line4')
            old = _fields(app)
            for name, value in EDITS[edit].items():
                getattr(app, '_new_shell_' + name).set(value)
            app._new_shell_stress_or_force.set(mode)
            edited, questions = _fields(app), cones._answer(tk, app, monkeypatch, choice)
            app.new_structure()
            assert len(questions) == 1 and 'line3' in questions[0], (mode, choice)
            if choice is None:
                assert 'line4' not in app._line_to_struc and _fields(app) == edited
                app.new_structure()
                assert len(questions) == 2
                continue
            # the side that is not right differs by a factor 1000; what was typed stays
            wanted = dict(old, **({'smsd': old['smsd'] * 1000, 'tTsd': old['tTsd'] * 1000} if choice == 'forces' else
                                  {name: old[name] / 1000 for name in ('Msd', 'M2sd', 'Tsd')}))
            wanted.update({name: value for name, value in EDITS[edit].items() if name in LOADS})
            stored = app._line_to_struc['line4'][5].get_main_properties()
            if mode == STRESS:
                got = [abs(stored['smsd'][0]) / 1e6, stored['tTsd'][0] / 1e6]
                assert got == pytest.approx([abs(wanted['smsd']), wanted['tTsd']], rel=1e-9)
            else:
                got = [stored['cone ' + name][0] for name in ('M1sd', 'M2sd', 'Tsd')]
                assert got == pytest.approx([wanted['Msd'], wanted['M2sd'], wanted['Tsd']], rel=1e-9)
            assert cones._consistent(app._line_to_struc['line4'][5])
            app.new_structure()
            assert len(questions) == 1


@pytest.mark.gui
@pytest.mark.parametrize('domain', ['Unstiffened shell (Force input)', 'Unstiffened panel (Stress input)'])
def test_the_loads_of_an_old_cone_are_asked_about_in_another_shell_domain(application, domain, tmp_path, monkeypatch):
    tk, app = application
    _old_cone_in_the_fields(app, FORCE, tmp_path, monkeypatch)
    app._new_calculation_domain.set(domain)
    app.calculation_domain_selected(event=object())
    questions = cones._answer(tk, app, monkeypatch, None)
    app.new_structure()
    assert len(questions) == 1 and 'line4' not in app._line_to_struc


@pytest.mark.gui
@pytest.mark.parametrize('by', ['click', 'arrow key'])
@pytest.mark.parametrize('sound', ['cone', 'cylinder'])
def test_a_sound_line_in_the_fields_ends_the_questions(application, sound, by, tmp_path, monkeypatch):
    tk, app = application
    cones._open(app, cones._old_file(app, FORCE, tmp_path, monkeypatch))
    app._line_to_struc.pop('line4')
    if sound == 'cone':
        cones._make(app, FORCE, line='line1', Msd=70, M2sd=10, Tsd=5)
    else:
        app._active_line, app._line_is_active = 'line1', True
        app._new_calculation_domain.set('Unstiffened shell (Force input)')
        app._new_shell_stress_or_force.set(FORCE)
        for name, value in (('radius', 3000), ('thk', 30), ('Nsd', 500), ('Msd', 70), ('Tsd', 5), ('Qsd', 50)):
            getattr(app, '_new_shell_' + name).set(value)
        app.new_structure()
    _select(app, 'line3')
    if by == 'click':
        _select(app, 'line1')
    else:
        app._active_line = 'line1'
        app.update_frame()
    assert _fields(app)['Msd'] == pytest.approx(70, rel=1e-4) and _fields(app)['Tsd'] == pytest.approx(5, rel=1e-4)
    assert _fields(app)['M2sd'] == (10 if sound == 'cone' else 0)
    _select(app, 'line4')
    app._new_calculation_domain.set(cones.CONE)
    app.calculation_domain_selected(event=object())
    app.new_structure()  # a question would be an error here
    assert cones._consistent(app._line_to_struc['line4'][5])


@pytest.mark.gui
def test_a_newly_typed_cone_is_never_taken_for_an_old_one(application):
    tk, app = application
    app._line_to_struc.pop('line4')
    te = 30 * math.cos(math.atan(1000 / 3000))
    stress = 1000 * 1e3 / (math.pi * 2000 ** 2 * te)  # by chance 1000 times less than M = 1000 kNm gives
    cones._make(app, FORCE, line='line4', Msd=1000, M2sd=0, Tsd=0, smsd=stress, tTsd=0)
    assert app._line_to_struc['line4'][5].get_main_properties()['cone M1sd'][0] == 1000


@pytest.mark.gui
@pytest.mark.parametrize('simplified', [False, True], ids=['modelling', 'single-calculation'])
def test_opening_another_project_takes_the_faulty_loads_out_of_the_fields(application, simplified, tmp_path,
                                                                         monkeypatch):
    tk, app = application
    _old_cone_in_the_fields(app, FORCE, tmp_path, monkeypatch)
    old = _fields(app)
    app._simplified_calculation_mode = simplified
    app.open_example()
    assert not {name for name, value in _fields(app).items() if value == old[name] != 0}
    app._simplified_calculation_mode = False
    app._line_to_struc.pop('line4')
    _select(app, 'line4')
    app._new_calculation_domain.set(cones.CONE)
    app.new_structure()
    assert 'line4' in app._line_to_struc


@pytest.mark.gui
@pytest.mark.parametrize('choice', ['forces', None], ids=['forces', 'cancel'])
def test_the_single_calculation_asks_about_an_old_cone(application, choice, tmp_path, monkeypatch):
    tk, app = application
    path = cones._old_file(app, FORCE, tmp_path, monkeypatch)
    app._simplified_calculation_mode = True
    app._single_line_name = app._active_line = 'line3'
    cones._open(app, path)  # a question would be an error here
    app._single_line_name = app._active_line = 'line3'
    app._line_is_active = True
    old = cones._pair(app._line_to_struc['line3'][5])
    app.set_selected_variables('line3')
    app._new_shell_Tsd.set(60)
    app._new_shell_stress_or_force.set(STRESS)
    app._line_is_active = False  # the mode selects its line by itself
    questions = cones._answer(tk, app, monkeypatch, choice)
    app.new_structure()
    assert len(questions) == 1
    new = cones._pair(app._line_to_struc['line3'][5])
    if choice is None:
        assert new == old
    else:
        assert cones._resultant(new) == pytest.approx(cones._resultant(cones._expected(old, 'forces')), rel=1e-6)


@pytest.mark.gui
def test_after_return_settled_an_old_cone_the_fields_are_settled_too(application, tmp_path, monkeypatch):
    tk, app = application
    cones._open(app, cones._old_file(app, STRESS, tmp_path, monkeypatch, smsd=-0.01, tTsd=0.002))
    app._simplified_calculation_mode = True
    app._active_line, app._line_is_active = 'line3', True
    app.set_selected_variables('line3')
    window = r4._cylinder_window(tk, app, True)
    r4._single_candidate(window, 40)
    window.run_optimizaion()
    questions = cones._answer(tk, app, monkeypatch, 'stresses')
    window.save_and_close()
    app.new_structure()
    assert len(questions) == 1


# -- 3. a run holds the input (what gets through: test_review_of3_20261228); windows closed meanwhile -----------------
def _close_box(widget):
    """As the window manager closes a window; a grab does not stop it."""
    script = widget.tk.call('wm', 'protocol', widget, 'WM_DELETE_WINDOW')
    widget.tk.eval(script) if script else widget.destroy()


def _run_and_close(tk, app, monkeypatch, close):
    """A cost study of the single window; close() is called during its first solve. Returns (window, solves)."""
    app._parent.deiconify()
    window = r4._single_window(tk, app, 'line3', r4.PRESCRIPTIVE, True)
    r4._set_bounds(window, 28)
    window._frame.update()
    window._frame.grab_set()
    solves, original = [], op.run_optmizataion

    def solve(*args, **kwargs):
        solves.append(1)
        if len(solves) == 1:
            window._frame.after(0, close)
        return original(*args, **kwargs)

    monkeypatch.setattr(op, 'run_optmizataion', solve)
    monkeypatch.setattr(tk.messagebox, 'askyesno', lambda *args, **kwargs: True)
    window._new_weld_study_delta.set(0.5)
    window._show_weight_weld_study_results = lambda rows: None
    del app.messages[:]
    window.run_weight_weld_study()  # three solves
    return window, solves


@pytest.mark.gui
def test_a_run_goes_on_where_no_grab_can_be_had(application, monkeypatch):
    tk, app = application
    window = r4._single_window(tk, app, 'line3', r4.PRESCRIPTIVE, True)
    r4._set_bounds(window, 28)
    call = window._frame.tk.call

    class Interpreter:  # as Tk on other systems for a window that is not on the screen
        def __getattr__(self, name):
            return getattr(app._parent.tk, name)

        def call(self, *args):
            if args[:2] == ('grab', 'set'):
                raise tk.TclError('grab failed: window not viewable')
            return call(*args)

    window.run_button.tk = Interpreter()
    window.run_optimizaion()
    assert window._opt_results[0] is not None and window.run_button.cget('state') == 'normal'


@pytest.mark.gui
def test_the_main_window_can_be_closed_during_a_run(application, monkeypatch):
    tk, app = application
    saved = []
    monkeypatch.setattr(tk.messagebox, 'showwarning', lambda *args, **kwargs: 'no')
    monkeypatch.setattr(app, 'save_no_dialogue', lambda **kwargs: saved.append(1))
    errors = []
    monkeypatch.setattr(app._parent, 'report_callback_exception', lambda *args: errors.append(args))
    _, solves = _run_and_close(tk, app, monkeypatch, lambda: _close_box(app._parent))
    app._parent.destroy = lambda: None  # done, for the fixture
    assert solves == [1] and saved == [1] and not app.messages and not errors
    with pytest.raises(tk.TclError):
        app._parent.winfo_exists()


@pytest.mark.gui
def test_the_main_window_that_is_not_closed_after_all_goes_on(application, monkeypatch):
    tk, app = application
    monkeypatch.setattr(tk.messagebox, 'showwarning', lambda *args, **kwargs: 'cancel')
    monkeypatch.setattr(app, 'save_no_dialogue', lambda **kwargs: None)
    window, solves = _run_and_close(tk, app, monkeypatch, lambda: _close_box(app._parent))
    assert len(solves) == 3 and not app.messages
    assert app._parent.grab_current() == window._frame and window.run_button.cget('state') == 'normal'


@pytest.mark.gui
@pytest.mark.parametrize('closed', ['window', 'its child'])
def test_another_optimiser_window_can_be_closed_during_a_run(application, closed, monkeypatch):
    tk, app = application
    other = r4._single_window(tk, app, 'line4', r4.PRESCRIPTIVE, True)
    other.open_cost_study_window()
    (child,) = [item for item in other._frame.winfo_children() if isinstance(item, tk.Toplevel)]
    grabs = []

    def close():
        _close_box(other._frame if closed == 'window' else child)
        grabs.append(app._parent.grab_current())

    window, solves = _run_and_close(tk, app, monkeypatch, close)
    assert len(solves) == 3 and not app.messages and not child.winfo_exists()
    assert grabs == [window.run_button]  # the run kept the input
    assert app._parent.grab_current() == window._frame and window.run_button.bindtags()[1] == 'Button'


# -- 4. the search counts ring stiffeners and frames with their own profile type --------------------------------------
# One candidate: shell r 2.5 m, thk 40 mm, 10 m long; circumference c = 2 pi 2.5 = 15.708 m.
# Longitudinals T 200x10 + 100x10, spacing 0.7 m: c / 0.7 = 22.44 of 10 m. Ring stiffeners 200x10 + 100x10, pitch 5 m:
# 2. Heavy frames 500x10 + 100x10, pitch 2.5 m: 4. All 6 rings: 6 c = 94.248 m.
# Weld to the shell: two lines for T and flat bars, one for L and bulbs; web to flange: two lines, none for flat bars.
#   longitudinals 22.44 * 10 * 2 = 448.799 m to the shell, as much to the flanges
#   rings to the shell, at r = 2.5 m: 188.496 m (T, FB) or 94.248 m (L, bulb)
#   rings to the flanges, at r - web height, two lines (FB none):
#     ring stiffeners 2 * 2 * 2 pi 2.3 = 57.805 m, frames 4 * 2 * 2 pi 2.0 = 100.531 m
#   built-up T: 448.799 * 2 + 188.496 + 57.805 + 100.531 = 1244.43 m
#   built-up L, L-bulb: 448.799 * 2 + 94.248 + 57.805 + 100.531 = 1150.18 m
# Steel: shell c 0.04 10 = 6.28319 m3, longitudinals 22.44 * 10 * 0.003 = 0.67320 m3,
#   ring stiffeners 2 (pi (2.5^2 - 2.3^2) 0.01 + 2 pi 2.3 0.001) = 2 (0.030159 + 0.014451) m3,
#   frames 4 (pi (2.5^2 - 2.0^2) 0.01 + 2 pi 2.0 0.001) = 4 (0.070686 + 0.012566) m3; flat bars without the second term
# type: (weld length, weld length of built-up sections [m], weight [kg])
RINGS = {'T': (637.2945, 1244.4296, 57922.12), 'L': (543.0467, 1150.1818, 57922.12),
         'L-bulb': (543.0467, 1150.1818, 57922.12), 'FB': (637.2945, 1086.0935, 57300.65)}


@pytest.mark.gui
@pytest.mark.parametrize('algorithm', ['anysmart', 'scipy_de cylinder'])
@pytest.mark.parametrize('ring_type', RINGS)
def test_the_cylinder_search_counts_rings_with_their_profile_type(application, ring_type, algorithm, monkeypatch):
    tk, app = application
    for part in ('stf', 'frame'):
        getattr(app, f'_new_shell_ring_{part}_type').set(ring_type)
    cylinder = of3._kind(tk, app, of3.ORTHOGONAL)
    flange_w, flange_thk = (0, 0) if ring_type == 'FB' else (0.1, 0.01)
    if ring_type == 'FB':
        for part in (cylinder.RingStfObj, cylinder.RingFrameObj):  # thick enough to pass; the search keeps them
            part.tw, part.b, part.tf = 60, 0, 0
    bounds = [[0.04, 2.5, 5, 5, 10, 0, 0, 0], [0.7, 0, 0.2, 0.01, 0.1, 0.01, 0, 0],
              [0, 0, 0.2, 0.01, flange_w, flange_thk, 0, 0], [0, 0, 0.5, 0.01, flange_w, flange_thk, 0, 0]]
    counted, original = {}, op.calc_cylinder_objective_value

    def value(x, **kwargs):
        result = original(x, **kwargs)
        counted.setdefault(key, set()).add(round(result, 6))
        return result

    monkeypatch.setattr(op, 'calc_cylinder_objective_value', value)
    for key, costs, builtup in (('weld', (0, 1), False), ('built-up', (0, 1), True), ('steel', (1, 0), False)):
        op.run_optmizataion(copy.deepcopy(cylinder), bounds, bounds, 0, [[0.0] * 8] * 4, algorithm=algorithm,
                            trials=20, processes=1, cylinder=True, cost_factors=costs, weld_metric='weld_length',
                            builtup_stiffener=builtup)
    for key, wanted in zip(('weld', 'built-up', 'steel'), RINGS[ring_type]):
        (got,) = counted[key]
        assert got == pytest.approx(wanted, rel=1e-6), key


# -- 5. what stress input does with the forces is said ----------------------------------------------------------------
@pytest.mark.gui
def test_the_question_says_what_stress_input_does_with_signed_forces(application, tmp_path, monkeypatch):
    tk, app = application
    cones._open(app, cones._old_file(app, FORCE, tmp_path, monkeypatch, Msd=-800, M2sd=600, Tsd=-50))
    factors = {}
    for mode in (FORCE, STRESS):
        app._line_to_struc.pop('line4', None)
        _select(app, 'line3')
        _select(app, 'line4')
        app._new_shell_stress_or_force.set(mode)
        questions = cones._answer(tk, app, monkeypatch, 'forces')
        app.new_structure()
        (question,) = questions
        stored = app._line_to_struc['line4'][5]
        forces = [stored.get_main_properties()['cone ' + name][0] for name in ('M1sd', 'M2sd', 'Tsd')]
        wanted = [-800, 600, -50] if mode == FORCE else [1000, 0, 50]
        assert forces == pytest.approx(wanted, rel=1e-6)
        assert ('one bending moment and a torsion without sign' in question) is (mode == STRESS)
        factors[mode] = stored.get_utilization_factors()['Unstiffened conical shell']
    assert factors[FORCE] == pytest.approx(factors[STRESS], rel=1e-6)


# -- 6. the question of another choice names the checks of the search -------------------------------------------------
@pytest.mark.gui
@pytest.mark.parametrize('multiple', [False, True], ids=['single', 'multiple'])
def test_the_question_names_what_the_search_checked(application, multiple, monkeypatch):
    """The main window says prescriptive with 1.1; the optimiser window checks SemiAnalytical."""
    tk, app = application
    if multiple:
        window = r4._multiple(tk, app, ['line3'], r4.PRESCRIPTIVE, True, False)
    else:
        window = r4._single_window(tk, app, 'line3', r4.PRESCRIPTIVE, True)
        r4._set_bounds(window, 28)
    r4._check_method(window, r4.SEMI, multiple)
    window._new_processes.set(1)
    window.run_optimizaion()
    app._new_material_factor.set(2.0)
    (question,) = of3._asked(tk, window, monkeypatch, False)
    searched = question[question.index('line3 was searched'):]
    assert f'"{r4.SEMI}"' in searched and r4.PRESCRIPTIVE not in searched and 'factor 1.1 ' in searched
    app._new_buckling_method.set(r4.SEMI)
    app._new_material_factor.set(1.1)  # what the search checked
    assert not of3._asked(tk, window, monkeypatch, False)
