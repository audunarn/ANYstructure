"""The optimiser's minimum shear area check: that of the main window."""
import math

import numpy as np
import pytest

from anystruct import optimize as op
from anystruct import solver_feedback
from tests import test_review_r3_20261228 as r3

PRESSURES = [0.05, 0.2, 0.4]  # MPa
SHEAR = (False, False, True) + (False,) * 7
OFF = (False,) * 10
WEBS = [0.0002 * step for step in range(1, 126)]  # 0.2 to 25 mm


def _x(structure, web_thk):
    return [0.7, 0.024, 0.4, web_thk, 0.15, 0.02, structure.Plate.span, structure.Plate.girder_lg]


def _candidate(structure, x, pressure):
    candidate = op.create_new_calc_obj(structure, x)[0]
    candidate.lat_press = pressure
    return candidate


def _by_hand(candidate, pressure):
    """(minimum, actual) shear area in m2, DNV-OS-C101 as in the main window: As = l s p / (2 tau_pds)."""
    stiffener = candidate.Stiffener
    fyd = stiffener.get_fy() / 1e6 / stiffener.mat_factor
    x1, x2 = stiffener.sigma_x1, stiffener.sigma_x2
    sigma = (x1 if abs(x1) > abs(x2) else x2) if x1 * x2 >= 0 else max(x1, x2)
    if fyd ** 2 <= sigma ** 2:
        minimum = math.inf
    else:
        tau = 0.577 * math.sqrt(fyd ** 2 - sigma ** 2)
        minimum = stiffener.span * stiffener.get_s() * (pressure * 1000) / (2 * tau) * 1e3 / 1e6
    actual = stiffener.get_web_thk() * (stiffener.get_web_h() + stiffener.get_pl_thk() + stiffener.get_fl_thk())
    return minimum, actual


@pytest.mark.parametrize('pressure', PRESSURES)
def test_a_panel_is_rejected_on_shear_area_alone(pressure):
    structure = r3._structure()
    outcomes = set()
    for web_thk in WEBS:
        x = _x(structure, web_thk)
        minimum, actual = _by_hand(_candidate(structure, x, pressure), pressure)
        result = op.any_constraints_all(x, structure, pressure, float('inf'), chk=SHEAR)
        outcomes.add(actual >= minimum)
        assert result[0] is (actual >= minimum), (web_thk, minimum, actual, result[1])
        assert op.any_constraints_all(x, structure, pressure, float('inf'), chk=OFF)[0] is True
        assert result[3][5] == pytest.approx(minimum / actual, rel=1e-12)
        if not result[0]:
            assert result[1] == 'Minimum shear area'
        else:  # the main window's own test of the accepted panel, with its pressure in kPa
            stiffener = _candidate(structure, x, pressure).Stiffener
            assert stiffener.is_acceptable_shear_area(stiffener.get_shear_area(), pressure * 1000)
    assert outcomes == {True, False}


def _thin(structure, pressure):
    """A candidate that fails on shear area."""
    x = _x(structure, 0.003)
    minimum, actual = _by_hand(_candidate(structure, x, pressure), pressure)
    assert actual < minimum
    return np.array(x)


@pytest.mark.parametrize('algorithm', ['anysmart', 'scipy_de'])
@pytest.mark.parametrize('girder', [False, True], ids=['stiffened', 'girder'])
def test_every_search_rejects_on_shear_area(algorithm, girder):
    structure = r3._structure(girder=girder)
    x = _thin(structure, 0.4)
    kwargs = dict(pressure=0.4, algorithm=algorithm, x=x)
    assert r3._optimise(structure, SHEAR, **kwargs)[0] is None
    accepted = r3._optimise(structure, OFF, **kwargs)
    assert accepted[0] is not None
    result = r3._optimise(structure, SHEAR, pressure=0.0, algorithm=algorithm, x=x)
    assert result[0] is not None and set(r3._ok_reasons(result)) == {'Check OK'}
    assert not solver_feedback.not_checked_lines([('', result[0])])


def test_the_weight_and_cost_filters_use_the_shear_check():
    structure = r3._structure()
    x = _thin(structure, 0.4)
    for cost_factors in (None, (1.0, 1.0)):
        result = op.run_optmizataion(structure, x, x, 0.4, r3.DELTAS, algorithm='anysmart', const_chk=SHEAR,
                                     processes=1, use_weight_filter=True, cost_factors=cost_factors)
        assert result[0] is None


def test_an_omitted_pressure_is_no_pressure():
    """Without the weight filter; with it an omitted pressure already failed in the section modulus check before."""
    structure = r3._structure()
    x = _thin(structure, 0.4)
    result = op.run_optmizataion(structure, x, x, None, r3.DELTAS, algorithm='anysmart', const_chk=SHEAR,
                                 processes=1, use_weight_filter=False)
    assert result[0] is not None and set(r3._ok_reasons(result)) == {'Check OK'}
    assert op.any_constraints_all(x, structure, None, float('inf'), chk=SHEAR)[0] is True


def test_harmonising_rejects_on_shear_area():
    from tests.test_review_r2_20261228 import _multiple_window

    structure = r3._structure()
    x = _thin(structure, 0.4)
    results = {'line1': [structure, None, True, [(True, 'Check OK', x, [])]]}
    assert _multiple_window({'line1': structure}, {'line1': 0.4}, OFF, 1.15, results).opt_harmonizer_historic()
    results = {'line1': [structure, None, True, [(True, 'Check OK', x, [])]]}
    window = _multiple_window({'line1': structure}, {'line1': 0.4}, SHEAR, 1.15, results)
    assert window.opt_harmonizer_historic() is False


def test_an_unstiffened_panel_says_that_shear_area_is_not_checked():
    from anystruct import calc_structure as calc

    base = r3._structure()
    structure = calc.AllStructure(Plate=base.Plate, Stiffener=None, Girder=None, main_dict=r3.ex.prescriptive_main_dict)
    assert [check for check, _ in op.unchecked_checks(structure, SHEAR)] == ['Shear area']
    assert not op.unchecked_checks(base, SHEAR)


@pytest.mark.gui
@pytest.mark.parametrize('pressure', [0.1, 0.25, 0.4])
def test_the_returned_panel_passes_the_main_window_shear_area_check(pressure, monkeypatch):
    from tests import test_review_r4_20261228 as r4

    for tk, app in r4.application.__wrapped__(monkeypatch):
        app.get_highest_pressure = lambda line, limit_state='ULS': {'normal': pressure * 1e6, 'slamming': None}
        window = r4._single_window(tk, app, 'line3', r4.PRESCRIPTIVE, True)
        r4._check_method(window, r4.PRESCRIPTIVE)
        window._new_check_buckling.set(False)
        window._new_check_shear_area.set(True)
        r4._set_bounds(window, 24)
        window._new_web_thk_lower.set(1)
        window._new_web_thk_upper.set(16)
        window._new_delta_web_thk.set(1)
        window.run_optimizaion()
        chosen = window._opt_results[0]
        assert chosen is not None
        rejected = [item for item in window._opt_results[-1] if item[1] == 'Minimum shear area']
        assert rejected, 'no candidate was rejected on shear area'
        window.save_and_close()
        app._line_to_struc['line3'][0].need_recalc = True
        state = app.get_color_and_calc_state()
        assert state['colors']['line3']['shear'] == 'green'
