"""Fixes from the second review round of the solver update."""
import math
import multiprocessing
import os
import re
import subprocess
import sys
import textwrap
import time
import types
from pathlib import Path

import numpy as np
import pytest

from anystruct import calc_structure as calc
from anystruct import example_data as ex
from anystruct import optimize as op
from anystruct import optimize_multiple_window as multiple
from anystruct import solver_feedback
from anystruct.semianalytical_design import design_usage_factors

SEMI = (True, True, True, False, False, False, False, True, False, False)
PRESCRIPTIVE = (True, True, True, True, False, False, False, False, False, False)
NUMERIC = (False, False, False, False, False, False, False, False, False, True)
DELTAS = np.array([0.05, 0.004, 0.05, 0.002, 0.05, 0.004])


def _structure(stiffened=True, **changes):
    values = dict(ex.obj_dict, **{'puls stiffener end': ['Continuous', ''],
                                  'puls buckling method': ['ultimate', '']})
    if not stiffened:
        values['puls sp or up'] = ['UP', '']
    values.update(changes)
    return calc.AllStructure(Plate=calc.CalcScantlings(values),
                             Stiffener=calc.CalcScantlings(values) if stiffened else None,
                             Girder=None, main_dict=ex.prescriptive_main_dict)


def _set_material_factor(structure, material_factor):
    for part in (structure.Plate, structure.Stiffener):
        if part is not None:
            part.mat_factor = material_factor
    return structure


def _x(structure, plate_thk, web_h=0.4, web_thk=0.012, fl_w=0.15, fl_thk=0.02):
    return [0.7, plate_thk, web_h, web_thk, fl_w, fl_thk, structure.Plate.span, structure.Plate.girder_lg]


def _candidate(structure, x, pressure_mpa, scaling=1):
    parts = [None if part is None else op.create_new_calc_obj(part, x, fdwn=scaling, fup=0.5)[0]
             for part in (structure.Plate, structure.Stiffener)]
    item = calc.AllStructure(Plate=parts[0], Stiffener=parts[1], Girder=None,
                             main_dict=structure.get_main_properties()['main dict'])
    item.lat_press = pressure_mpa
    return [item, None]


def _design_uf(structure, pressure_kpa, material_factor):
    """The usage factor of the main window."""
    solved = op.semi_analytical.solve_anystructure_panel(structure, pressure_kpa)
    buckling, ultimate, refusal = design_usage_factors(
        op.semi_analytical, structure, pressure_kpa, material_factor, solved['buckling_usage_factor'],
        solved['ultimate_usage_factor'])
    assert not refusal
    return ultimate, solved['ultimate_usage_factor']


def _var(value):
    return types.SimpleNamespace(get=lambda: value)


def _multiple_window(lines, pressures, chk, material_factor, results):
    window = multiple.CreateOptimizeMultipleWindow.__new__(multiple.CreateOptimizeMultipleWindow)
    window._line_to_struc = {line: [lines[line], None, None, [], {}, None] for line in lines}
    window._opt_results = results
    names = ('sec_mod', 'min_pl_thk', 'shear_area', 'buckling', 'fatigue', 'slamming', 'local_buckling',
             'semi_analytical_buckling', 'ml_numeric_buckling')
    for name, value in zip(names, chk[:8] + chk[9:]):
        setattr(window, f'_new_check_{name}', _var(value))
    window._new_fup = window._new_fdwn = _var(0.5)
    window._new_weld_bias = _var(0.0)
    window._new_weld_metric = _var('weld_consumables')
    window._new_include_builtup_weld = _var(False)
    window._new_processes = _var(1)
    window._keep_spacing = _var(False)
    window._get_selected_material_factor = lambda: material_factor
    window.get_pressure_input = lambda line: {'lateral pressure': pressures[line], 'fatigue pressure': None,
                                              'fatigue object': None, 'slamming pressure': 0}
    return window


# -- 1. one acceptance for the semi-analytical method ----------------------------------------------------------------
@pytest.mark.parametrize('material_factor', [0.8, 1.0, 1.15])
def test_harmoniser_vectors_are_those_of_the_optimiser(material_factor):
    structure = _set_material_factor(_structure(), material_factor)
    rows = [(_candidate(structure, _x(structure, thickness), 0.2), None, 200.0)
            for thickness in (0.012, 0.016, 0.020)]
    window = multiple.CreateOptimizeMultipleWindow.__new__(multiple.CreateOptimizeMultipleWindow)
    window._new_processes = _var(1)
    harmonised = window._predict_semi_analytical_for_to_run(rows)
    single = [op._predict_semi_analytical_uf(item, press) for item, _, press in rows]
    assert np.asarray(harmonised) == pytest.approx(np.array(single), rel=1e-9)
    for vector, (item, _, press) in zip(single, rows):  # the same verdict as the main window
        design, _raw = _design_uf(item[0], press, material_factor)
        assert (vector[1] < vector[3]) == (design < 1)


def test_harmonising_rejects_a_panel_the_main_window_rejects():
    """gamma_M 0.8: raw UF x gamma_M passes, the design check with fy / gamma_M does not."""
    structure = _set_material_factor(_structure(), 0.8)
    pressure = 0.1
    for thickness in np.arange(0.008, 0.030, 0.0005):
        x = _x(structure, float(thickness))
        design, raw = _design_uf(_candidate(structure, x, pressure, scaling=0.5)[0], pressure * 1000, 0.8)
        if raw * 0.8 < 0.99 and design > 1.01:
            break
    else:
        pytest.fail('no candidate that separates the two checks')
    results = {'line1': [structure, None, True, [(True, 'Check OK', x, [])]]}
    window = _multiple_window({'line1': structure}, {'line1': pressure},
                              (False,) * 7 + (True, False, False), 0.8, results)
    assert window.opt_harmonizer_historic() is False
    assert window._opt_results['line1'][0] is None


def test_only_one_module_calls_the_usage_factor_predictors():
    package = Path(op.__file__).parent
    callers = {path.name for path in package.glob('*.py')
               if re.search(r'\.predict_anystructure_uf\w*\(', path.read_text(encoding='utf-8'))}
    assert callers == {'optimize.py'}


# -- 2. harmonising unstiffened plates -------------------------------------------------------------------------------
@pytest.mark.parametrize('chk', [SEMI, PRESCRIPTIVE], ids=['semianalytical', 'prescriptive'])
def test_harmonising_unstiffened_plates(chk):
    chk = (False,) + chk[1:2] + (False,) + chk[3:]
    pressures = {'line1': 0.05, 'line2': 0.12}
    lines = {line: _set_material_factor(_structure(stiffened=False), 1.15) for line in pressures}
    results = {}
    for line, pressure in pressures.items():
        structure = lines[line]
        results[line] = list(op.run_optmizataion(
            structure, np.array(_x(structure, 0.012, 0, 0, 0, 0)), np.array(_x(structure, 0.040, 0, 0, 0, 0)),
            pressure, DELTAS, algorithm='anysmart', const_chk=chk, processes=1, use_weight_filter=False,
            material_factor=1.15))
        assert results[line][0] is not None, line
    needed = max(results[line][0].Plate.get_pl_thk() for line in pressures)
    window = _multiple_window(lines, pressures, chk, 1.15, results)
    assert window.opt_harmonizer_historic() is True
    for line in pressures:
        chosen = window._opt_results[line][0]
        assert chosen.Stiffener is None
        assert chosen.Plate.get_pl_thk() == pytest.approx(needed)


def test_harmonising_unstiffened_plates_with_ml_numeric():
    structure = _structure(stiffened=False, **{'puls sp or up': ['SP', '']})
    results = {'line1': [structure, None, True, [(True, 'Check OK', _x(structure, 0.02, 0, 0, 0, 0), [])]]}
    window = _multiple_window({'line1': structure}, {'line1': 0.05}, NUMERIC, 1.15, results)
    window._get_selected_ml_algo = lambda: {}
    rows = [(_candidate(structure, _x(structure, 0.02, 0, 0, 0, 0), 0.05), None, 50.0)]
    assert window._predict_ml_numeric_for_to_run(rows).shape == (1, 3)  # groups the plate, without a stiffener
    window._predict_ml_numeric_for_to_run = lambda to_run: np.tile([0.5, 0.5, 1.0], (len(to_run), 1))
    assert window.opt_harmonizer_historic() is True


def test_unstiffened_results_can_be_drawn():
    drawn = []

    class Canvas:
        def __getattr__(self, name):
            return lambda *args, **kwargs: drawn.append(kwargs.get('text'))

    window = multiple.CreateOptimizeMultipleWindow.__new__(multiple.CreateOptimizeMultipleWindow)
    window._canvas_opt, window._prop_canvas_dim, window._draw_scale, window._opt_results = Canvas(), (500, 450), 500, {}
    plate = _structure(stiffened=False)
    window.draw_properties(init_obj=plate, opt_obj=plate)
    assert any(text and text.startswith('Optimized - Pl.:') for text in drawn)


# -- 3. algorithms that cannot do what is asked ----------------------------------------------------------------------
@pytest.mark.parametrize('algorithm', ['random', 'random_no_delta', 'anydetail'])
@pytest.mark.parametrize('chk, method', [(SEMI, 'SemiAnalytical'), (NUMERIC, 'ML-Numeric'),
                                         (PRESCRIPTIVE, 'prescriptive')])
def test_unsupported_algorithms_are_refused_before_the_search(algorithm, chk, method, monkeypatch):
    calls = []
    monkeypatch.setattr(op, 'any_constraints_all', lambda *a, **k: calls.append(1) or (False, '', None, []))
    structure = _structure()
    with pytest.raises(ValueError) as error:
        op.run_optmizataion(structure, np.array(_x(structure, 0.012, 0.25, 0.01, 0.1, 0.012)),
                            np.array(_x(structure, 0.024)), 0.12, DELTAS, algorithm=algorithm, const_chk=chk,
                            trials=10, processes=1)
    assert f"'{algorithm}'" in str(error.value) and method in str(error.value)
    assert not calls


# -- 4. processes ----------------------------------------------------------------------------------------------------
def _rows(count=1):
    structure = _structure()
    return [(_candidate(structure, _x(structure, 0.012 + 0.001 * index), 0.05), None, 50.0)
            for index in range(count)]


def _no_pool(*args, **kwargs):
    raise AssertionError('no process may be started here')


def _filtered(count, processes):
    structure = _structure()
    xs = [_x(structure, 0.012 + 0.001 * index) for index in range(count)]
    return op.get_filtered_results(xs, structure, 0.05, float('inf'), chk=SEMI, processes=processes)


@pytest.mark.parametrize('count, daemon', [(1, False), (20, True)])
def test_one_candidate_and_a_daemonic_process_use_the_serial_path(count, daemon, monkeypatch):
    monkeypatch.setattr(op, 'Pool', _no_pool)
    if daemon:
        monkeypatch.setattr(multiprocessing.current_process(), '_config',
                            dict(multiprocessing.current_process()._config, daemon=True))
    ok, not_ok = _filtered(count, 2)
    assert len(ok) + len(not_ok) == count
    assert op._solve_semi_analytical_candidates(_rows(count), 0.87, 2).shape == (count, 4)


def test_harmonising_in_a_daemonic_process_starts_no_pool(monkeypatch):
    monkeypatch.setattr(multiple, 'Pool', _no_pool)
    monkeypatch.setattr(multiprocessing.current_process(), '_config',
                        dict(multiprocessing.current_process()._config, daemon=True))
    structure = _structure()
    results = {'line1': [structure, None, True, [(True, 'Check OK', _x(structure, 0.02), [])]]}
    window = _multiple_window({'line1': structure}, {'line1': 0.05}, SEMI, 1.15, results)
    assert window.opt_harmonizer_historic() is True


def _table(result):
    return np.array(result)


def test_real_pools_give_the_same_values_in_the_same_order():
    rows = _rows(24)
    serial = _table(op._solve_semi_analytical_candidates(rows, 0.87, 1))
    assert serial[:, 2].all() and len({tuple(row) for row in serial}) > 1
    for processes in (2, 6):
        assert np.array_equal(_table(op._solve_semi_analytical_candidates(rows, 0.87, processes)), serial)

    def verdicts(processes):
        ok, not_ok = _filtered(12, processes)
        return [[(item[0], item[1], [float(v) for v in item[2][:6]]) for item in part] for part in (ok, not_ok)]

    assert verdicts(1) == verdicts(2) == verdicts(6)


def test_an_error_in_a_worker_reaches_the_caller_and_leaves_no_process():
    rows = _rows(8)
    rows[5] = rows[5][:2]  # not a candidate
    with pytest.raises(ValueError, match='unpack'):
        op._solve_semi_analytical_candidates(rows, 0.87, 2)
    deadline = time.time() + 30
    while multiprocessing.active_children() and time.time() < deadline:
        time.sleep(0.1)
    assert not multiprocessing.active_children()


@pytest.mark.parametrize('module, window, method', [
    ('optimize_window', 'CreateOptimizeWindow', 'run_optimizaion'),
    ('optimize_window', 'CreateOptimizeWindow', 'run_weight_weld_study'),
    ('optimize_multiple_window', 'CreateOptimizeMultipleWindow', 'run_optimizaion'),
    ('optimize_geometry', 'CreateOptGeoWindow', 'run_optimizaion'),
    ('optimize_cylinder', 'CreateOptimizeCylinderWindow', 'run_optimizaion'),
])
def test_an_error_during_an_optimisation_is_shown(module, window, method, monkeypatch):
    import importlib
    from tkinter import messagebox

    target = importlib.import_module('anystruct.' + module)
    shown = []
    monkeypatch.setattr(messagebox, 'showerror', lambda title=None, message=None, **kwargs: shown.append(message))

    class Broken:
        def __getattr__(self, name):
            raise RuntimeError('worker failed')

    with pytest.raises(RuntimeError):
        getattr(getattr(target, window), method)(Broken())
    assert shown and 'worker failed' in shown[0]


KILLED_PARENT = textwrap.dedent('''
    import sys, tkinter as tk
    sys.path[:0] = {path!r}
    sys.path.insert(0, {tests!r})
    import test_review_r2_20261228 as t
    if __name__ == '__main__':
        root = tk.Tk()
        root.after(10, lambda: t.op._solve_semi_analytical_candidates(t._rows(200) * 20, 0.87, 2))
        root.mainloop()
''')


@pytest.mark.gui
def test_ending_the_program_during_a_solve_leaves_no_process(tmp_path):
    psutil = pytest.importorskip('psutil')
    script = tmp_path / 'parent.py'
    script.write_text(KILLED_PARENT.format(path=sys.path, tests=str(Path(__file__).parent)), encoding='utf-8')
    parent = subprocess.Popen([sys.executable, str(script)], stderr=subprocess.DEVNULL)
    try:
        process, children, deadline = psutil.Process(parent.pid), [], time.time() + 60
        while len(children) < 2 and time.time() < deadline:
            time.sleep(0.2)
            children = process.children(recursive=True)
        assert len(children) >= 2, 'no worker processes started'
        time.sleep(2)
    finally:
        parent.kill()
        parent.wait(30)
    _, alive = psutil.wait_procs(children, timeout=60)
    assert not alive


# -- 5. the FE command line and export -------------------------------------------------------------------------------
def test_exported_low_confidence_is_that_of_the_session(monkeypatch):
    from anystruct import api, fe_plate_fields

    class LowOnTop:
        def __init__(self, domain):
            pass

        def __getattr__(self, name):
            return lambda *args, **kwargs: None

        def get_buckling_results(self, **kwargs):
            # only the fy / gamma_M solve has low confidence: the solver's own nested result says high
            return {'selected UF': 0.37, 'confidence': 'low', 'result': {'confidence': 'high'}}

    monkeypatch.setattr(api, 'FlatStru', LowOnTop)
    field = types.SimpleNamespace(field_id='f1', span_m=0.45, spacing_m=0.8, shell_section_thickness_m=0.018,
                                  members=())
    stress = types.SimpleNamespace(field_id='f1', sigma_x1_mpa=1.0, sigma_x2_mpa=1.0, sigma_y1_mpa=1.0,
                                   sigma_y2_mpa=1.0, tau_xy_mpa=1.0)
    monkeypatch.setattr(fe_plate_fields, '_flat_structure_domain_for_field', lambda item: 'Flat plate, unstiffened')
    monkeypatch.setattr(fe_plate_fields, 'summarize_panel_stresses', lambda stresses: [{}])
    record = fe_plate_fields.calculate_field_buckling([field], [stress])[0]
    panel = types.SimpleNamespace(buckling_result=record)
    assert fe_plate_fields.FeaBucklingPanel.low_confidence.fget(panel) is True
    assert record['low_confidence'] is True


# -- 6. usage factors that are not numbers ---------------------------------------------------------------------------
def _buckling(plate=0.4, stiffener=0.3, **local):
    return {'Plate': {'Plate buckling': plate},
            'Stiffener': {'Overpressure plate side': stiffener, 'Overpressure stiffener side': 0.3,
                          'Resistance between stiffeners': 0.2, 'Shear capacity': 0.1},
            'Girder': {'Overpressure plate side': 0, 'Overpressure girder side': 0, 'Shear capacity': 0},
            'Local buckling': dict({'Stiffener': [400.0, 90.0], 'Girder': [500.0, 100.0],
                                    'Torsional buckling beta': '1.0'}, **local)}


BAD = [math.nan, None, -math.inf, math.inf, np.float64('nan')]


def _broken_results():
    for bad in BAD:
        yield _buckling(plate=bad)
        yield _buckling(stiffener=bad)
        yield _buckling(**{'Sniped end plate yield': bad})
    missing = _buckling()
    del missing['Stiffener']['Shear capacity']
    yield missing
    missing = _buckling()
    del missing['Plate']
    yield missing
    yield dict(_buckling(), Girder=None)


@pytest.mark.parametrize('result', list(_broken_results()))
def test_a_usage_factor_that_is_no_number_fails_and_hides_nothing(result):
    from anystruct import fe_plate_fields, report_generator

    values = [value for _, value in solver_feedback.prescriptive_usage_factors(result)]
    assert max(values) == math.inf and not all(value <= 1 for value in values)
    assert report_generator.highest_buckling_utilization(result) == math.inf
    if 'Plate' in result:
        assert fe_plate_fields._selected_uf_from_buckling_result({'result': result}) == math.inf
    checked = solver_feedback.checked_prescriptive(result)
    assert [value for _, value in solver_feedback.prescriptive_usage_factors(checked)] == values


def test_the_optimiser_rejects_a_usage_factor_that_is_no_number(monkeypatch):
    structure = _structure()
    monkeypatch.setattr(type(structure), 'plate_buckling',
                        lambda self, optimizing=False: _buckling(stiffener=math.nan))
    checks = (False, False, False, True, False, False, False, False, False, False)
    result = op.any_constraints_all(_x(structure, 0.018), structure, 0.0, float('inf'), chk=checks)
    assert result[:2] == (False, 'Buckling') and result[3][3] == math.inf


def test_the_sniped_end_check_can_be_shown_only(monkeypatch):
    result = _buckling(**{'Sniped end plate yield': 1.5})
    assert max(value for _, value in solver_feedback.prescriptive_usage_factors(result)) == 1.5  # default
    monkeypatch.setattr(solver_feedback, 'SNIPED_END_YIELD_GOVERNS', False)
    assert max(value for _, value in solver_feedback.prescriptive_usage_factors(result)) == 0.4
    assert solver_feedback.checked_prescriptive(result)['Local buckling']['Sniped end plate yield'] == 1.5


# -- 7. the PDF report -----------------------------------------------------------------------------------------------
@pytest.mark.gui
@pytest.mark.parametrize('bare', [0, 1], ids=['bare-first', 'bare-second'])
def test_pdf_text_stays_on_the_page_and_bare_lines_are_listed(bare, monkeypatch, tmp_path):
    tk = pytest.importorskip('tkinter')
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfbase.pdfmetrics import stringWidth
    from reportlab.pdfgen.canvas import Canvas
    from reportlab.pdfgen.textobject import PDFTextObject
    from anystruct import main_application

    monkeypatch.setattr(main_application.Application, '_prompt_startup_calculation_mode', lambda self: None)
    root = tk.Tk()
    root.withdraw()
    try:
        app = main_application.Application(root)
        app.open_example()
        names = sorted(app._line_dict)
        stiffened = [n for n in names if app._line_to_struc.get(n, [None])[0] is not None
                     and app._line_to_struc[n][0].Stiffener is not None]
        pair = names[:2]
        assert set(pair) <= set(stiffened)
        app._new_buckling_method.set('SemiAnalytical S3/U3')
        app._active_line, app._line_is_active = pair[1 - bare], True
        app.set_selected_variables(pair[1 - bare])
        app._new_field_len.set(450)
        app._new_stf_spacing.set(800)
        app.new_structure()
        app._line_to_struc.pop(pair[bare])
        app.update_frame()
        drawn, on_page = [], []
        real_line, real_draw = PDFTextObject.textLine, Canvas.drawText

        def record(self, text=''):
            drawn.append((self, self.getX(), stringWidth(text, self._fontname, self._fontsize), text))
            return real_line(self, text)

        monkeypatch.setattr(PDFTextObject, 'textLine', record)
        monkeypatch.setattr(Canvas, 'drawText', lambda self, item: on_page.append(item) or real_draw(self, item))
        monkeypatch.chdir(tmp_path)
        monkeypatch.setattr(os, 'startfile', lambda *args: None, raising=False)
        monkeypatch.setattr(main_application.filedialog, 'asksaveasfilename', lambda **kwargs: str(tmp_path / 'r.pdf'))
        app.report_generate()
        shown = [item for item in drawn if item[0] in on_page]
        texts = [item[3] for item in shown]
        assert any('(no structural properties defined)' in text for text in texts)
        assert any(pair[bare] + ' ***' in text for text in texts)
        assert 'MUCH HIGHER' in ' '.join(text.strip() for text in texts)
        wide = [(x + width, text) for _, x, width, text in shown if x + width > A4[0]]
        assert not wide, wide[:3]
    finally:
        root.destroy()
