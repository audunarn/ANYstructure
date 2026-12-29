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
