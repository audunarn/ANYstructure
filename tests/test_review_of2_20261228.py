"""Findings of the second review of the old optimiser faults (FINAL-r2 of review-asof), 2026-12-28."""
import copy

import pytest

from tests import test_review_of1_20261228 as of1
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
