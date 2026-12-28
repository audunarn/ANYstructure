"""Findings of the review of the old optimiser faults (FINAL-r1 of review-asof), 2026-12-28."""
import math

import pytest

from anystruct import optimize as op
from tests import test_old_faults_20261228 as old
from tests import test_review_r3_20261228 as r3
from tests import test_review_r4_20261228 as r4

application = r4.application
DOMAIN = old.DOMAIN


def _descendants_grab(window):
    window._frame.update()
    holder = window._frame.grab_current()
    return None if holder is None else str(holder)


# -- 1. the record of a result follows the accepted candidate ---------------------------------------------------------
@pytest.mark.gui
def test_a_study_does_not_replace_the_record_of_the_accepted_result(application, monkeypatch):
    tk, app = application
    window = old._edited_pressure_window(tk, app, 0.1)
    before = r4._model(app)
    window._new_design_pressure.set(window._lateral_pressure)
    window._new_weld_study_delta.set(1.0)
    window._show_weight_weld_study_results = lambda rows: None
    questions = old._answers(monkeypatch, tk, True)
    window.run_weight_weld_study()
    del questions[:]
    monkeypatch.setattr(tk.messagebox, 'askyesno', lambda title, message, **kwargs: questions.append(message) or False)
    window.save_and_close()
    assert len(questions) == 1 and '100 kPa' in questions[0]
    assert r4._model(app) == before and window._frame.winfo_exists()

