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
