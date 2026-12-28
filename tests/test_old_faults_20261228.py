"""Faults of the optimiser windows that exist since before the review of 2026-12-28.

The expected values are properties: what the user chose or entered is what the search uses, a run gives the same result
twice, and a result goes back to the model only as its own run accepted it.
"""
import copy
import inspect
import math
import types

import numpy as np
import pytest

from anystruct import optimize as op
from tests import test_review_r3_20261228 as r3
from tests import test_review_r4_20261228 as r4

application = r4.application  # the real application with the example project, messages collected
BUCKLING = (False, False, False, True) + (False,) * 6
DOMAIN = 'Longitudinal Stiffened shell  (Force input)'  # a cylinder


# -- 1. the chosen stress scaling factors -----------------------------------------------------------------------------
def _x(structure, plate_thk):
    return np.array([0.7, plate_thk, 0.4, 0.012, 0.15, 0.02, structure.Plate.span, structure.Plate.girder_lg])


def _record_factors(monkeypatch):
    original = op.any_constraints_all
    signature = inspect.signature(original)
    seen = []

    def spy(*args, **kwargs):
        bound = signature.bind(*args, **kwargs)
        bound.apply_defaults()
        seen.append((bound.arguments['fdwn'], bound.arguments['fup']))
        return original(*args, **kwargs)

    monkeypatch.setattr(op, 'any_constraints_all', spy)
    return seen


def test_anysmart_does_not_accept_what_fails_with_the_chosen_scaling_factors():
    """A thicker plate: with fup = 0 the stresses stay, with the default 0.5 they are reduced."""
    structure = r3._structure()
    x = _x(structure, 0.028)
    pressure = next(p for p in np.arange(0.05, 3.0, 0.01)
                    if op.any_constraints_all(x, structure, p, float('inf'), chk=BUCKLING)[0]
                    and not op.any_constraints_all(x, structure, p, float('inf'), chk=BUCKLING, fdwn=0, fup=0)[0])
    options = dict(algorithm='anysmart', const_chk=BUCKLING, processes=1, use_weight_filter=False)
    assert op.run_optmizataion(structure, x, x, pressure, r3.DELTAS, **options)[0] is not None
    assert op.run_optmizataion(structure, x, x, pressure, r3.DELTAS, fdwn=0, fup=0, **options)[0] is None


@pytest.mark.parametrize('algorithm', ['anysmart', 'scipy_de'])
@pytest.mark.parametrize('weight_filter', [True, False], ids=['filter', 'no-filter'])
def test_every_check_of_a_search_has_the_chosen_scaling_factors(algorithm, weight_filter, monkeypatch):
    structure = r3._structure()
    x = _x(structure, 0.028)
    seen = _record_factors(monkeypatch)
    op.run_optmizataion(structure, x, x, 0.1, r3.DELTAS, algorithm=algorithm, const_chk=BUCKLING, processes=1,
                        use_weight_filter=weight_filter, trials=5, fdwn=0.3, fup=0.2)
    assert seen and set(seen) == {(0.3, 0.2)}


@pytest.mark.parametrize('algorithm', ['anysmart', 'scipy_de'])
def test_every_check_of_a_span_search_has_the_chosen_scaling_factors(algorithm, monkeypatch):
    """The span search: its search of the sections, and that it is given the factors of the run."""
    structure = r3._structure()
    x = _x(structure, 0.028)
    seen = _record_factors(monkeypatch)
    op.any_smart_loop_geometric(x.copy(), x.copy(), r3.DELTAS, [structure], [0.1], const_chk=BUCKLING, fat_obj=[None],
                                fat_press=[None], slamming_press=[0], processes=1, algorithm=algorithm, trials=5,
                                fdwn=0.3, fup=0.2)
    assert seen and set(seen) == {(0.3, 0.2)}

    class Reached(Exception):
        pass

    def sections(*args, **kwargs):
        assert (kwargs['fdwn'], kwargs['fup']) == (0.3, 0.2)
        raise Reached

    monkeypatch.setattr(op, 'any_smart_loop_geometric', sections)
    with pytest.raises(Reached):
        op.run_optmizataion([structure, structure], x.copy(), x.copy(), [0.1, 0.1], r3.DELTAS, algorithm=algorithm,
                            const_chk=BUCKLING, processes=1, use_weight_filter=False, fdwn=0.3, fup=0.2,
                            is_geometric=True, fatigue_obj=[None, None], fat_press_ext_int=[None, None],
                            slamming_press=[0, 0], min_max_span=(2, 6), tot_len=8)


# -- 2. a design pressure edited in the optimiser window --------------------------------------------------------------
def _edited_pressure_window(tk, app, pressure_mpa):
    window = r4._single_window(tk, app, 'line3', r4.PRESCRIPTIVE, True)
    r4._set_bounds(window, 20)
    for name, value in (('spacing', 760), ('web_h', 400), ('web_thk', 12), ('fl_w', 150), ('fl_thk', 20)):
        for end in ('upper', 'lower'):
            getattr(window, f'_new_{name}_{end}').set(value)
    window._new_design_pressure.set(pressure_mpa)
    window.run_optimizaion()
    assert window._opt_results[0] is not None
    return window


def _answers(monkeypatch, tk, answer):
    questions = []
    monkeypatch.setattr(tk.messagebox, 'askyesno',
                        lambda title, message, **kwargs: questions.append(message) or answer)
    return questions


@pytest.mark.gui
@pytest.mark.parametrize('answer', [False, True], ids=['no', 'yes'])
def test_return_warns_when_the_panel_fails_with_the_lines_own_pressure(application, answer, monkeypatch):
    tk, app = application
    window = _edited_pressure_window(tk, app, 0.1)
    line_pressure = window._lateral_pressure
    assert line_pressure == pytest.approx(0.41261, rel=1e-4)
    chosen = window._opt_results[0]
    accepted_uf = r4._accepted_uf(r4._accepted_checks(window._opt_results, chosen), r4.PRESCRIPTIVE)
    at_line = op.any_constraints_all(window._result_x_from_structure(chosen), chosen, line_pressure, float('inf'),
                                     chk=window._get_constraint_tuple())
    assert not at_line[0] and at_line[1] == 'Buckling'
    before = r4._model(app)
    questions = _answers(monkeypatch, tk, answer)
    window.save_and_close()
    assert len(questions) == 1
    assert f'{accepted_uf:.3f}' in questions[0] and f'{at_line[3][3]:.3f}' in questions[0]
    assert '100 kPa' in questions[0] and '412.61 kPa' in questions[0]
    if answer:
        assert app._line_to_struc['line3'][0].Plate.get_pl_thk() == pytest.approx(0.02)
    else:
        assert r4._model(app) == before and window._frame.winfo_exists()


@pytest.mark.gui
def test_return_asks_nothing_when_the_panel_also_passes_the_lines_own_pressure(application, monkeypatch):
    tk, app = application
    window = r4._single_window(tk, app, 'line3', r4.PRESCRIPTIVE, True)
    r4._set_bounds(window, 28)
    window._new_design_pressure.set(0.1)
    window.run_optimizaion()
    assert window._opt_results[0] is not None
    questions = _answers(monkeypatch, tk, False)
    window.save_and_close()
    assert not questions and app._line_to_struc['line3'][0].Plate.get_pl_thk() == pytest.approx(0.028)


# -- 3. nothing is returned while a search runs -----------------------------------------------------------------------
def _press_during(window, method_name, monkeypatch):
    """Press Return and Run, and call Return, in the middle of the search."""
    pressed = []
    original = getattr(window, method_name)

    def run(*args, **kwargs):
        if pressed:  # a Run that got through: once is enough
            pressed.append(('run again', 'run again'))
            return original(*args, **kwargs)
        pressed.append((str(window.run_button.cget('state')), str(window.close_and_save.cget('state'))))
        window.close_and_save.invoke()
        window.run_button.invoke()
        window.save_and_close()
        return original(*args, **kwargs)

    monkeypatch.setattr(window, method_name, run)
    return pressed


def _check_nothing_returned(tk, app, window, pressed, before):
    assert pressed and set(pressed) == {('disabled', 'disabled')}
    assert window._frame.winfo_exists() and r4._model(app) == before
    assert str(window.run_button.cget('state')) == 'normal' == str(window.close_and_save.cget('state'))


@pytest.mark.gui
def test_the_single_window_returns_nothing_while_it_searches(application, monkeypatch):
    tk, app = application
    window = r4._single_window(tk, app, 'line3', r4.PRESCRIPTIVE, True)
    r4._set_bounds(window, 28)
    window.run_optimizaion()  # a first result, which the second run must not leave to be returned
    before = r4._model(app)
    pressed = _press_during(window, '_run_optimizer_with_weld_bias', monkeypatch)
    window.run_optimizaion()
    assert len(pressed) == 1
    _check_nothing_returned(tk, app, window, pressed, before)


@pytest.mark.gui
def test_a_search_that_stops_with_an_error_leaves_no_result(application, monkeypatch):
    tk, app = application
    window = r4._single_window(tk, app, 'line3', r4.PRESCRIPTIVE, True)
    r4._set_bounds(window, 28)
    window.run_optimizaion()

    def fail(*args, **kwargs):
        raise RuntimeError('stopped')

    monkeypatch.setattr(window, '_run_optimizer_with_weld_bias', fail)
    with pytest.raises(RuntimeError):
        window.run_optimizaion()
    assert not window._opt_results
    assert str(window.run_button.cget('state')) == 'normal'


@pytest.mark.gui
def test_the_multiple_window_returns_nothing_while_it_searches(application, monkeypatch):
    tk, app = application
    before = r4._model(app)
    window = r4._multiple(tk, app, ['line3', 'line4'], r4.PRESCRIPTIVE, True, False)
    pressed = []
    original = op.run_optmizataion

    def run(*args, **kwargs):
        pressed.append((str(window.run_button.cget('state')), str(window.close_and_save.cget('state'))))
        window.close_and_save.invoke()
        window.save_and_close()
        return original(*args, **kwargs)

    monkeypatch.setattr(op, 'run_optmizataion', run)
    window.run_optimizaion()
    assert len(pressed) == 2
    _check_nothing_returned(tk, app, window, pressed, before)


@pytest.mark.gui
def test_the_cylinder_window_returns_nothing_while_it_searches(application, monkeypatch):
    tk, app = application
    r4._cylinder_line(app, DOMAIN)
    window = r4._cylinder_window(tk, app, True)
    r4._single_candidate(window, 40)
    window.run_optimizaion()
    before = r4._model(app)
    pressed = _press_during(window, '_run_optimizer_with_weld_bias', monkeypatch)
    window.run_optimizaion()
    _check_nothing_returned(tk, app, window, pressed, before)


# -- 4 and 5. the cylinder window --------------------------------------------------------------------------------------
def _stresses(cylinder):
    return [cylinder.sasd, cylinder.smsd, cylinder.tTsd, cylinder.tQsd, cylinder.shsd]


def _cylinder_run(tk, app, domain, entered):
    r4._cylinder_line(app, domain)
    window = r4._cylinder_window(tk, app, True)
    r4._single_candidate(window, 40)
    for (group, column), value in entered.items():
        for end in (0, 2):
            window._new_geo_data[group][end][column].set(value)
    window.run_optimizaion()
    return window


@pytest.mark.gui
def test_the_cylinder_search_uses_the_entered_lengths(application):
    tk, app = application
    window = _cylinder_run(tk, app, DOMAIN, {(0, 2): 2500, (0, 3): 6000, (0, 4): 7000})
    chosen = window._opt_results[0]
    assert chosen is not None
    shell = chosen.ShellObj
    assert (shell.dist_between_rings, shell.length_of_shell, shell.tot_cyl_length) == pytest.approx((2.5, 6, 7))


@pytest.mark.gui
def test_a_second_identical_cylinder_run_gives_the_same_result(application):
    tk, app = application
    window = _cylinder_run(tk, app, DOMAIN, {})
    entered = [window._new_sasd.get(), window._new_smsd.get(), window._new_tTsd.get(), window._new_tQsd.get(),
               window._new_shsd.get()]
    first = _stresses(window._opt_results[0])
    assert first != pytest.approx(entered)  # the thicker shell scales the stresses
    window.run_optimizaion()
    assert _stresses(window._opt_results[0]) == pytest.approx(first, rel=1e-12)
    assert [window._new_sasd.get(), window._new_smsd.get(), window._new_tTsd.get(), window._new_tQsd.get(),
            window._new_shsd.get()] == entered


# -- 6. the pressure side of the single window -------------------------------------------------------------------------
@pytest.mark.gui
def test_the_pressure_side_starts_as_the_lines_own_and_has_effect(application):
    tk, app = application
    window = r4._single_window(tk, app, 'line3', r4.PRESCRIPTIVE, True)
    own = app._line_to_struc['line3'][0].get_main_properties()['main dict']['pressure side'][0]
    assert window._new_pressure_side.get() == own
    r4._set_bounds(window, 28)
    factors = {}
    for side in ('plate side', 'stiffener side'):
        window._new_pressure_side.set(side)
        window.run_optimizaion()
        chosen = window._opt_results[0]
        assert chosen.get_main_properties()['main dict']['pressure side'][0] == side
        factors[side] = r4._accepted_uf(r4._accepted_checks(window._opt_results, chosen), r4.PRESCRIPTIVE)
    assert factors['plate side'] != pytest.approx(factors['stiffener side'])
    assert 'pressure side' in window._result_label.cget('text')
    window.save_and_close()
    line = app._line_to_struc['line3'][0]
    assert line.get_main_properties()['main dict']['pressure side'][0] == 'stiffener side'
    assert r4._main_uf(app, 'line3', r4.PRESCRIPTIVE) == pytest.approx(factors['stiffener side'], rel=1e-9)


# -- 7. 'Keep spacing' of the multiple optimiser -----------------------------------------------------------------------
@pytest.mark.gui
@pytest.mark.parametrize('keep', [False, True], ids=['off', 'on'])
def test_keep_spacing_decides_the_spacing_bounds(application, keep):
    tk, app = application
    window = r4._multiple(tk, app, ['line3'], r4.PRESCRIPTIVE, True, False)
    window._new_spacing_lower.set(600)
    window._new_spacing_upper.set(800)
    window._keep_spacing.set(keep)
    structure = window._line_structure('line3')
    own = structure.Plate.get_s()
    expected = (own, own) if keep else (0.6, 0.8)
    assert (window.get_lower_bounds(structure)[0], window.get_upper_bounds(structure)[0]) == pytest.approx(expected)


# -- 8. a resize of the main window only redraws -----------------------------------------------------------------------
def _entries(app):
    """Every input variable of the main window."""
    import tkinter as tk
    return {name: str(value.get()) for name, value in vars(app).items()
            if isinstance(value, tk.Variable) and name.startswith('_new_')}


def _click_on(app, line, monkeypatch):
    """A left click on the middle of a line, as the user selects it."""
    ends = [app.get_point_canvas_coord(f'point{point}') for point in app._line_dict[line]]
    x, y = ((ends[0][i] + ends[1][i]) / 2 for i in (0, 1))
    canvas = app._main_canvas
    monkeypatch.setattr(canvas, 'winfo_pointerx', lambda: int(x) + canvas.winfo_rootx())
    monkeypatch.setattr(canvas, 'winfo_pointery', lambda: int(y) + canvas.winfo_rooty())
    app.button_1_click(types.SimpleNamespace(x=x, y=y))


def _resize(app):
    """What a resize of the window does 150 ms later."""
    app._resize_after_id = app._parent.after(0, app._finish_resize)
    app._parent.update()


@pytest.mark.gui
@pytest.mark.parametrize('three_d', [False, True], ids=['2d', '3d'])
def test_a_resize_keeps_what_is_typed_and_a_selection_still_loads(application, three_d, monkeypatch):
    tk, app = application
    app._new_show_prop_3d.set(three_d)
    _click_on(app, 'line3', monkeypatch)
    assert app._active_line == 'line3'
    app._new_material_factor.set(1.07)
    app._new_plate_thk.set(33)
    app._new_stf_web_h.set(444)
    app._new_sigma_x1.set(123)
    app._new_field_len.set(3210)
    typed = _entries(app)
    app._main_canvas.delete('all')
    _resize(app)
    assert app._main_canvas.find_all()  # the resize does redraw
    assert _entries(app) == typed
    for line in ('line4', 'line3'):  # selecting loads the stored values of the line
        _click_on(app, line, monkeypatch)
        assert app._active_line == line
        structure = app._line_to_struc[line][0]
        assert app._new_material_factor.get() == structure.Plate.mat_factor
        assert app._new_plate_thk.get() == pytest.approx(structure.Plate.get_pl_thk() * 1000)


@pytest.mark.gui
def test_the_spacing_is_kept_by_default_and_the_unused_entries_are_marked(application):
    """As before the box had effect: an ordinary run does not search the spacing, which takes 40 times as long."""
    tk, app = application
    window = r4._multiple(tk, app, ['line3'], r4.PRESCRIPTIVE, True, False)
    structure = window._line_structure('line3')
    assert window._keep_spacing.get() is True
    assert window.get_lower_bounds(structure)[0] == window.get_upper_bounds(structure)[0] == structure.Plate.get_s()
    assert window._ent_spacing_upper.cget('background') == 'red'
    window._keep_spacing.set(False)
    assert window._ent_spacing_upper.cget('background') == 'white'
