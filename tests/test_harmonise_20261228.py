"""Harmonising the results of a multiple optimisation, from the optimiser results to the returned structures."""
import types

import numpy as np
import pytest

from anystruct import calc_structure as calc
from anystruct import example_data as ex
from anystruct import optimize as op
from anystruct import optimize_multiple_window as multiple

STOCKY = 'eq. 7.35 (stocky plates)'
DELTAS = np.array([0.05, 0.004, 0.05, 0.002, 0.05, 0.004])
STIFFENED = dict(ex.obj_dict, **{'puls stiffener end': ['Continuous', '']})
CHECKS = {'prescriptive': (True, True, True, False, False, False, False, False, False, False),
          'semianalytical': (True, True, True, False, False, False, False, True, False, False)}


def _structure():
    return calc.AllStructure(Plate=calc.CalcScantlings(STIFFENED), Stiffener=calc.CalcScantlings(STIFFENED),
                             Girder=None, main_dict=ex.prescriptive_main_dict)


class _InProcessPool:
    def __init__(self, *args):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def map(self, function, items):
        return [function(item) for item in items]


def _var(value):
    return types.SimpleNamespace(get=lambda: value)


@pytest.mark.parametrize('keep_spacing', [False, True])
@pytest.mark.parametrize('checks', sorted(CHECKS))
def test_harmonising_gives_every_line_the_same_panel(checks, keep_spacing, monkeypatch):
    if checks == 'semianalytical':
        monkeypatch.setitem(STIFFENED, 'puls buckling method', ['ultimate', ''])
    monkeypatch.setattr(multiple, 'Pool', _InProcessPool)
    chk = CHECKS[checks]
    pressures = {'line1': 0.05, 'line2': 0.12}
    window = multiple.CreateOptimizeMultipleWindow.__new__(multiple.CreateOptimizeMultipleWindow)
    window._line_to_struc = {line: [_structure(), None, None, [], {}, None] for line in pressures}
    window._opt_results = {}
    for line, pressure in pressures.items():
        structure = window._line_to_struc[line][0]
        span, girder_lg = structure.Plate.span, structure.Plate.girder_lg
        window._opt_results[line] = list(op.run_optmizataion(
            structure, np.array([0.7, 0.012, 0.25, 0.010, 0.10, 0.012, span, girder_lg]),
            np.array([0.7, 0.024, 0.40, 0.012, 0.15, 0.016, span, girder_lg]), pressure, DELTAS,
            algorithm='anysmart', const_chk=chk, processes=1, use_weight_filter=False, material_factor=1.15))
        assert window._opt_results[line][0] is not None
    names = ('sec_mod', 'min_pl_thk', 'shear_area', 'buckling', 'fatigue', 'slamming', 'local_buckling',
             'semi_analytical_buckling', 'ml_numeric_buckling')
    for name, value in zip(names, chk[:8] + chk[9:]):
        setattr(window, f'_new_check_{name}', _var(value))
    window._new_fup = window._new_fdwn = _var(0.5)
    window._new_weld_bias = _var(0.0)
    window._new_weld_metric = _var('weld_consumables')
    window._new_include_builtup_weld = _var(False)
    window._keep_spacing = _var(keep_spacing)
    window._get_selected_material_factor = lambda: 1.15
    window.get_pressure_input = lambda line: {'lateral pressure': pressures[line], 'fatigue pressure': None,
                                              'fatigue object': None, 'slamming pressure': 0}

    window._line_to_struc['line2'][0]._torsional_buckling_beta = STOCKY
    assert window.opt_harmonizer_historic() is True
    assert [window._opt_results[line][0]._torsional_buckling_beta for line in pressures] == ['1.0', STOCKY]
    chosen = [window._opt_results[line][0] for line in pressures]
    assert all(isinstance(item, calc.AllStructure) for item in chosen)
    dimensions = [(item.Plate.get_pl_thk(), item.Stiffener.get_web_h(), item.Stiffener.get_web_thk(),
                   item.Stiffener.get_fl_w(), item.Stiffener.get_fl_thk()) for item in chosen]
    assert dimensions[0] == pytest.approx(dimensions[1])
    if checks == 'semianalytical':  # each line's own check, with its own pressure
        for line, item in zip(pressures, chosen):
            solved = op._predict_semi_analytical_uf([item, None], pressures[line] * 1000)
            assert solved[2] == 1 and solved[1] < solved[3], line
    # what "Return to main window" hands over
    for line in pressures:
        assert window._opt_results[line][0:2][0].get_main_properties()['Stiffener'] is not None
