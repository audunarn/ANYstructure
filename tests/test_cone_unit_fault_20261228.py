"""Projects with cones saved by the old conversion: bending and torsion differ by 1000 between forces and stresses."""
import json
import math
import warnings

import pytest

from anystruct import api, cone_unit_fault, project_application
from anystruct import helper as hlp
from anystruct.calc_structure import CylinderAndCurvedPlate
from tests import test_review_r4_20261228 as r4

example = r4.application


@pytest.fixture
def application(example, monkeypatch):
    tk, app = example

    def unexpected(*args, **kwargs):
        raise AssertionError('unexpected question: ' + str(kwargs.get('message')))

    monkeypatch.setattr(tk.messagebox, 'askyesnocancel', unexpected)  # a real dialog would wait for ever
    return tk, app

CONE = 'Unstiffened conical shell (Force input)'
FORCE, STRESS = 1, 2
CURRENT = hlp.helper_cylinder_stress_to_force_to_stress


def old_conversion(stresses=None, forces=None, shell_t=0, shell_radius=0, psd=0, cone_r1=0, cone_r2=0, cone_alpha=0,
                   shell_lenght_l=0, conical=False, **kwargs):
    """The cone branches of the conversion as they were before 7c91748 (other shells: the current function)."""
    if not conical:
        return CURRENT(stresses=stresses, forces=forces, shell_t=shell_t, shell_radius=shell_radius, psd=psd, **kwargs)
    r = shell_radius if shell_radius not in [None, 0] else (cone_r1 + cone_r2) / 2
    te = shell_t * math.cos(math.radians(cone_alpha))
    pressure = psd * (1e6 if max(abs(shell_t), abs(r), abs(shell_lenght_l)) < 100 else 1)
    if stresses is None:
        Nsd, M1sd, M2sd, Tsd, Q1sd, Q2sd = forces
        sasd = pressure * r / (2 * te) + Nsd / (2 * math.pi * r * te) * 1000
        smsd = math.sqrt(math.pow(M1sd, 2) + math.pow(M2sd, 2)) * 1000 / (math.pi * math.pow(r, 2) * te)
        tTsd = Tsd * 1000 / (2 * math.pi * math.pow(r, 2) * te)
        tQsd = math.sqrt(math.pow(Q1sd, 2) + math.pow(Q2sd, 2)) * 1000 / (math.pi * r * te)
        return sasd, smsd, tTsd, tQsd, pressure * r / te
    sasd, smsd, tTsd, tQsd, shsd = stresses
    return ((sasd - pressure * r / (2 * te)) * (2 * math.pi * r * te) / 1000,
            smsd * math.pi * math.pow(r, 2) * te / 1000, 0, tTsd * 2 * math.pi * math.pow(r, 2) * te / 1000,
            tQsd * math.pi * r * te / 1000, 0, shsd)


ENTERED = {FORCE: {'Nsd': 500, 'Msd': 800, 'M2sd': 600, 'Tsd': 50, 'Qsd': 50, 'Q2sd': 0},
           STRESS: {'sasd': -20, 'smsd': -10, 'tTsd': 2, 'tQsd': 1, 'shsd': -5}}


def _make(app, mode, line='line3', **changed):
    """A cone on the line as a user makes it: inputs, then 'add structure'."""
    app._active_line, app._line_is_active = line, True
    app.set_selected_variables(line)
    app._new_calculation_domain.set(CONE)
    app._new_shell_stress_or_force.set(mode)
    values = dict({'psd': -0.05, 'thk': 30, 'cone_r1': 2000, 'cone_r2': 3000, 'cone_length': 3000}, **ENTERED[mode])
    values.update(changed)
    for name, value in values.items():
        getattr(app, f'_new_shell_{name}').set(value)
    app.new_structure()
    return app._line_to_struc[line][5]


def _old_file(app, mode, tmp_path, monkeypatch, **changed):
    with monkeypatch.context() as patch:
        patch.setattr(hlp, 'helper_cylinder_stress_to_force_to_stress', old_conversion)
        _make(app, mode, **changed)
        path = tmp_path / f'old_{mode}.txt'
        app.savefile(filename=str(path))
    return path


def _pair(cylinder):
    main = cylinder.get_main_properties()
    return {key: main[key][0] for key in ('smsd', 'tTsd', 'cone M1sd', 'cone M2sd', 'cone Tsd')}


def _consistent(cylinder):
    shell = cylinder.ShellObj
    state = cylinder.conical_stress_state(min(shell.cone_r1, shell.cone_r2))
    return (abs(cylinder.smsd) == pytest.approx(state['smsd'], rel=1e-6) and
            cylinder.tTsd == pytest.approx(abs(state['tTsd']), rel=1e-6))


def _expected(old, choice):
    """The consistent pair the choice stands for, from the faulty pair."""
    if choice == 'forces':
        return dict(old, smsd=abs(old['smsd']) * 1000, tTsd=abs(old['tTsd']) * 1000)
    return dict(old, **{key: old[key] / 1000 for key in ('cone M1sd', 'cone M2sd', 'cone Tsd')})


def _resultant(pair):
    """The check uses the resultant bending moment; a conversion from a stress gives it as M1sd."""
    pair = _magnitudes(pair)
    pair['cone M1sd'] = math.hypot(pair.pop('cone M1sd'), pair.pop('cone M2sd'))
    return pair


def _defaults(app):
    return app._build_project_hydration_defaults()


def _answer(tk, app, monkeypatch, answer):
    questions = []

    def ask(*args, **kwargs):
        questions.append(kwargs.get('message', ''))
        return {'forces': True, 'stresses': False, None: None}[answer]

    monkeypatch.setattr(tk.messagebox, 'askyesnocancel', ask)
    return questions


def _unit_faults(app):
    return [message for message in app.messages if 'unit fault' in message]


def _open(app, path):
    del app.messages[:]
    app.openfile(str(path))
    app._parent.update()


def _magnitudes(pair):
    return {key: abs(value) for key, value in pair.items()}


# -- recognition ------------------------------------------------------------------------------------------------------
@pytest.mark.gui
@pytest.mark.parametrize('mode', [FORCE, STRESS], ids=['force', 'stress'])
def test_an_old_cone_is_recognised_and_a_correct_one_is_not(application, mode, tmp_path, monkeypatch):
    tk, app = application
    assert not cone_unit_fault.cylinder_has_fault(_make(app, mode))
    _old_file(app, mode, tmp_path, monkeypatch)
    assert cone_unit_fault.cylinder_has_fault(app._line_to_struc['line3'][5])


@pytest.mark.gui
def test_zero_moments_and_cylinders_are_not_recognised_and_torsion_alone_is(application, tmp_path, monkeypatch):
    tk, app = application
    _old_file(app, FORCE, tmp_path, monkeypatch, Msd=0, M2sd=0, Tsd=0)
    assert not cone_unit_fault.cylinder_has_fault(app._line_to_struc['line3'][5])
    _old_file(app, FORCE, tmp_path, monkeypatch, Msd=0, M2sd=0)
    assert cone_unit_fault.cylinder_has_fault(app._line_to_struc['line3'][5])
    app._line_to_struc['line3'][5] = None  # else the question comes first
    r4._cylinder_line(app, 'Orthogonally Stiffened shell (Force input)')
    assert not cone_unit_fault.cylinder_has_fault(app._line_to_struc['line3'][5])


@pytest.mark.parametrize('unit', [1.0, 1000.0], ids=['metres', 'millimetres'])
def test_stresses_of_geometry_in_metres_or_millimetres_are_not_recognised(unit):
    geometry = dict(shell_t=0.03 * unit, shell_radius=2.0 * unit, cone_r1=2.0 * unit, cone_r2=3.0 * unit,
                    cone_alpha=18.0, shell_lenght_l=3.0 * unit, conical=True, psd=-0.05, geometry=9,
                    shell_spacing=3.0 * unit, CylinderAndCurvedPlate=CylinderAndCurvedPlate)
    sasd, smsd, tTsd, tQsd, shsd = CURRENT(forces=[500, 800, 600, 50, 50, 0], **geometry)
    stress = 1.0 if unit == 1.0 else 1e6
    main = {'geometry': [9], 'smsd': [smsd * stress], 'tTsd': [tTsd * stress], 'cone M1sd': [800],
            'cone M2sd': [600], 'cone Tsd': [50]}
    shell = {'cone r1': [2.0], 'cone r2': [3.0], 'cone alpha': [18.0], 'plate_thk': [0.03]}
    assert not cone_unit_fault.has_fault(main, shell)
    assert cone_unit_fault.has_fault(dict(main, smsd=[smsd * stress / 1000]), shell)


# -- opening ----------------------------------------------------------------------------------------------------------
@pytest.mark.gui
@pytest.mark.parametrize('mode', [FORCE, STRESS], ids=['force', 'stress'])
def test_opening_says_so_once_and_changes_nothing(application, mode, tmp_path, monkeypatch):
    tk, app = application
    path = _old_file(app, mode, tmp_path, monkeypatch)
    old = _pair(app._line_to_struc['line3'][5])
    with warnings.catch_warnings():
        warnings.simplefilter('error', cone_unit_fault.ConeUnitFaultWarning)  # a window gives a dialog only
        _open(app, path)
    (message,) = _unit_faults(app)
    assert 'line3' in message and 'as forces' in message and 'as stresses' in message
    assert _pair(app._line_to_struc['line3'][5]) == old
    saved = tmp_path / 'again.txt'
    app.savefile(filename=str(saved))
    _open(app, saved)
    assert len(_unit_faults(app)) == 1
    assert _pair(app._line_to_struc['line3'][5]) == old
    for part in ('shell structure properties',):
        assert json.loads(saved.read_text())[part]['line3']['Main class'] == \
            json.loads(path.read_text())[part]['line3']['Main class']


@pytest.mark.gui
def test_no_message_for_the_example_project_and_a_correct_cone(application, tmp_path):
    tk, app = application
    del app.messages[:]
    app.open_example()
    assert not _unit_faults(app)
    _make(app, STRESS)
    path = tmp_path / 'correct.txt'
    app.savefile(filename=str(path))
    with warnings.catch_warnings():
        warnings.simplefilter('error', cone_unit_fault.ConeUnitFaultWarning)
        _open(app, path)
        api.open_project(path, _defaults(app))
        api.load_project_state(path)
    assert not _unit_faults(app)


@pytest.mark.gui
def test_without_a_window_it_is_a_python_warning(application, tmp_path, monkeypatch):
    tk, app = application
    path = _old_file(app, STRESS, tmp_path, monkeypatch)
    del app.messages[:]
    for load in (lambda file: api.open_project(file, _defaults(app)), api.load_project_state,
                 lambda file: project_application.ProjectOpenService.open_path(
                     file, app._build_project_hydration_defaults())):
        with pytest.warns(cone_unit_fault.ConeUnitFaultWarning, match='line3'):
            load(path)
    assert not app.messages


# -- the choice -------------------------------------------------------------------------------------------------------
@pytest.mark.gui
@pytest.mark.parametrize('choice', ['forces', 'stresses', None], ids=['forces', 'stresses', 'cancel'])
@pytest.mark.parametrize('add_mode', [FORCE, STRESS], ids=['add-force', 'add-stress'])
@pytest.mark.parametrize('kind', [FORCE, STRESS], ids=['old-force', 'old-stress'])
def test_add_structure_asks_once_and_stores_a_consistent_pair(application, kind, add_mode, choice, tmp_path,
                                                             monkeypatch):
    tk, app = application
    _open(app, _old_file(app, kind, tmp_path, monkeypatch))
    app._active_line, app._line_is_active = 'line3', True
    app.cylinder_gui_mods()
    app._new_shell_stress_or_force.set(add_mode)
    app.calculation_domain_selected()  # the radio button
    old = _pair(app._line_to_struc['line3'][5])
    before = app._line_to_struc['line3'][5]
    fields = [app._new_shell_smsd.get(), app._new_shell_tTsd.get(), app._new_shell_Msd.get(),
              app._new_shell_Tsd.get()]
    questions = _answer(tk, app, monkeypatch, choice)
    app.new_structure()
    cylinder = app._line_to_struc['line3'][5]
    assert len(questions) == 1 and 'unit fault' in questions[0]
    if choice is None:
        assert cylinder is before and _pair(cylinder) == old
        assert fields == [app._new_shell_smsd.get(), app._new_shell_tTsd.get(), app._new_shell_Msd.get(),
                          app._new_shell_Tsd.get()]
        return
    assert _consistent(cylinder)
    assert _resultant(_pair(cylinder)) == pytest.approx(_resultant(_expected(old, choice)), rel=1e-6, abs=1e-6)
    app.new_structure()
    assert len(questions) == 1


@pytest.mark.gui
def test_loads_typed_over_are_not_replaced(application, tmp_path, monkeypatch):
    tk, app = application
    _open(app, _old_file(app, STRESS, tmp_path, monkeypatch))
    app._active_line, app._line_is_active = 'line3', True
    app.cylinder_gui_mods()
    app._new_shell_stress_or_force.set(FORCE)
    app.calculation_domain_selected()
    app._new_shell_Msd.set(123)
    app._new_shell_M2sd.set(0)
    _answer(tk, app, monkeypatch, 'stresses')
    app.new_structure()
    cylinder = app._line_to_struc['line3'][5]
    assert cylinder.get_main_properties()['cone M1sd'][0] == 123
    assert _consistent(cylinder)


@pytest.mark.gui
def test_a_faulty_pair_left_in_the_fields_is_asked_about_on_another_line(application, tmp_path, monkeypatch):
    tk, app = application
    _open(app, _old_file(app, FORCE, tmp_path, monkeypatch))
    app._active_line, app._line_is_active = 'line3', True
    app.cylinder_gui_mods()
    app._line_to_struc.pop('line4')
    app._active_line = 'line4'
    app._new_shell_stress_or_force.set(STRESS)
    questions = _answer(tk, app, monkeypatch, None)
    app.new_structure()
    assert len(questions) == 1 and 'line4' not in app._line_to_struc


@pytest.mark.gui
def test_the_usage_factor_is_as_before_and_carries_the_note_until_the_choice(application, tmp_path, monkeypatch):
    tk, app = application
    path = _old_file(app, STRESS, tmp_path, monkeypatch)
    usage = app._line_to_struc['line3'][5].get_utilization_factors()
    _open(app, path)

    def shown():
        app._active_line, app._line_is_active = 'line3', True
        app.cylinder_gui_mods()
        app._new_colorcode_utilization.set(True)
        app._new_label_color_coding.set(True)
        app.update_frame()
        app.draw_results(state=app.update_frame())
        return [canvas.itemcget(item, 'text') for canvas in (app._main_canvas, app._result_canvas)
                for item in canvas.find_all() if canvas.type(item) == 'text'
                and cone_unit_fault.NOTE in canvas.itemcget(item, 'text')]

    assert app._line_to_struc['line3'][5].get_utilization_factors() == usage
    assert len(shown()) == 2
    _answer(tk, app, monkeypatch, 'stresses')
    app.new_structure()
    assert shown() == []


@pytest.mark.gui
@pytest.mark.parametrize('choice', ['forces', 'stresses', None], ids=['forces', 'stresses', 'cancel'])
@pytest.mark.parametrize('kind', [FORCE, STRESS], ids=['old-force', 'old-stress'])
def test_return_of_the_optimiser_asks(application, kind, choice, tmp_path, monkeypatch):
    tk, app = application
    # the old stress input file: the search uses forces 1000 times too large, so the entered moments are small
    small = {'smsd': -0.01, 'tTsd': 0.002} if kind == STRESS else {}
    _open(app, _old_file(app, kind, tmp_path, monkeypatch, **small))
    app._active_line, app._line_is_active = 'line3', True
    app.cylinder_gui_mods()
    window = r4._cylinder_window(tk, app, True)
    r4._single_candidate(window, 40)
    window.run_optimizaion()
    assert window._opt_results and window._opt_results[0] is not None
    before = app._line_to_struc['line3'][5]
    old = _pair(before)
    questions = _answer(tk, app, monkeypatch, choice)
    del app.messages[:]
    window.save_and_close()
    cylinder = app._line_to_struc['line3'][5]
    assert len(questions) == 1
    if choice is None:
        assert cylinder is before and _pair(cylinder) == old
    elif choice == 'stresses':  # the search used the other forces: the line is settled, the result is not installed
        assert cylinder is before and cylinder.ShellObj.thk == pytest.approx(0.03)
        assert _consistent(cylinder) and any('search again' in message for message in app.messages)
    else:
        assert cylinder.ShellObj.thk == pytest.approx(0.04) and _consistent(cylinder)


@pytest.mark.gui
def test_the_pdf_result_table_carries_the_note(application, tmp_path, monkeypatch):
    from anystruct import main_application, report_generator

    tk, app = application
    _open(app, _old_file(app, STRESS, tmp_path, monkeypatch))
    paragraphs, original = [], report_generator.Paragraph
    monkeypatch.setattr(report_generator, 'Paragraph',
                        lambda text, *args, **kwargs: paragraphs.append(text) or original(text, *args, **kwargs))
    monkeypatch.setattr(main_application.os, 'startfile', lambda *args: None, raising=False)
    monkeypatch.setattr(main_application.filedialog, 'asksaveasfilename', lambda **kwargs: str(tmp_path / 't.pdf'))
    for line in [line for line in app._line_to_struc if line != 'line3']:
        del app._line_to_struc[line]  # the table lists cylinders only when the project has no flat panels
    app.table_generate()
    assert 'line3: ' + cone_unit_fault.NOTE in paragraphs
    assert (tmp_path / 't.pdf').stat().st_size > 0
