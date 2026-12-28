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
