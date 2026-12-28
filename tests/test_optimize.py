from copy import deepcopy

from anystruct import optimize as opt, example_data as ex, calc_structure as calc
from anystruct.api import CylStru
import numpy as np
import pytest

# Testing the Structure class

def _with_panel_default(obj_dict):
    obj_dict = deepcopy(obj_dict)
    obj_dict.setdefault('panel or shell', ['panel', ''])
    return obj_dict

@pytest.fixture
def opt_input():
    obj_dict = _with_panel_default(ex.obj_dict)
    fat_obj = ex.get_fatigue_object()
    fp = ex.get_fatigue_pressures()
    fat_press = ((fp['p_ext']['loaded'],fp['p_ext']['ballast'],fp['p_ext']['part']),
                 (fp['p_int']['loaded'],fp['p_int']['ballast'],fp['p_int']['part']))
    x0 = [obj_dict['spacing'][0], obj_dict['plate_thk'][0], obj_dict['stf_web_height'][0], obj_dict['stf_web_thk'][0],
          obj_dict['stf_flange_width'][0], obj_dict['stf_flange_thk'][0], obj_dict['span'][0], 10]
    scantlings = calc.CalcScantlings(obj_dict)
    obj = calc.AllStructure(Plate=scantlings, Stiffener=scantlings, Girder=None, main_dict=ex.prescriptive_main_dict)
    lat_press = 271.124
    upper_bounds = np.array([0.6, 0.01, 0.3, 0.01, 0.1, 0.01, 3.5, 10])
    lower_bounds = np.array([0.8, 0.02, 0.5, 0.02, 0.22, 0.03, 3.5, 10])
    deltas = np.array([0.05, 0.005, 0.05, 0.005, 0.05, 0.005])
    return obj, upper_bounds, lower_bounds, lat_press, deltas, fat_obj, fat_press, x0

def test_optimization(opt_input):
    obj, upper_bounds, lower_bounds, lat_press, deltas, fat_obj, fat_press, x0 = opt_input
    results = opt.run_optmizataion(obj, upper_bounds, lower_bounds, lat_press, deltas, algorithm='anysmart',
                                   fatigue_obj=fat_obj, fat_press_ext_int=fat_press)

    assert len(results) == 5
    assert results[3] in (True, False)


def test_unstiffened_flat_plate_optimization_keeps_plate_only_structure():
    obj_dict = _with_panel_default(ex.obj_dict)
    obj_dict['spacing'][0] = 0.7
    obj_dict['plate_thk'][0] = 0.018
    scantlings = calc.CalcScantlings(obj_dict)
    obj = calc.AllStructure(Plate=scantlings, Stiffener=None, Girder=None, main_dict=ex.prescriptive_main_dict)
    lower_bounds = np.array([obj.Plate.get_s(), obj.Plate.get_pl_thk(), 0.0, 0.0, 0.0, 0.0, obj.Plate.span, 10.0])
    upper_bounds = np.array([obj.Plate.get_s(), obj.Plate.get_pl_thk() + 0.002, 0.0, 0.0, 0.0, 0.0,
                             obj.Plate.span, 10.0])
    deltas = np.array([0.1, 0.002, 1.0, 1.0, 1.0, 1.0])

    results = opt.run_optmizataion(
        obj,
        lower_bounds,
        upper_bounds,
        lateral_pressure=0.001,
        deltas=deltas,
        algorithm='anysmart',
        const_chk=(False, True, False, True, False, False, False, False, False, False),
        processes=1,
        use_weight_filter=False,
    )

    assert results[0] is not None
    assert results[0].Stiffener is None
    assert results[0].Plate.get_pl_thk() == pytest.approx(obj.Plate.get_pl_thk())


def _conical_optimization_object():
    cyl = CylStru(calculation_domain="Unstiffened conical shell")
    cyl.set_material(mat_yield=355, emodule=210000, material_factor=1.15, poisson=0.3)
    cyl.set_conical_shell_geometry(r1=4000, r2=6500, length=5000, thickness=20)
    cyl.set_conical_forces(Nsd=-1000, M1sd=2000, M2sd=1000, Tsd=500, Q1sd=200, Q2sd=100, psd=-0.1)
    return cyl._CylinderMain


def test_conical_cylinder_optimizer_tuple_preserves_cone_geometry():
    cylinder = _conical_optimization_object()

    shell, long_stf, ring_stf, ring_frame = cylinder.get_x_opt()

    assert shell[1] == pytest.approx(cylinder.ShellObj.cone_equivalent_radius())
    assert shell[2] == pytest.approx(cylinder.ShellObj.cone_equivalent_length())
    assert shell[5] == pytest.approx(4.0)
    assert shell[6] == pytest.approx(6.5)
    assert shell[7] == pytest.approx(5.0)
    assert long_stf == [0 for _ in range(8)]
    assert ring_stf == [0 for _ in range(8)]
    assert ring_frame == [0 for _ in range(8)]


def test_create_new_cylinder_obj_keeps_conical_candidate_as_conical():
    cylinder = _conical_optimization_object()
    candidate = cylinder.get_x_opt()
    candidate[0][0] = 0.025
    candidate[0][5] = 4.2
    candidate[0][6] = 6.8
    candidate[0][7] = 5.4

    new_cylinder = opt.create_new_cylinder_obj(cylinder, candidate)

    assert new_cylinder.geometry == 9
    assert new_cylinder.ShellObj.thk == pytest.approx(0.025)
    assert new_cylinder.ShellObj.cone_r1 == pytest.approx(4.2)
    assert new_cylinder.ShellObj.cone_r2 == pytest.approx(6.8)
    assert new_cylinder.ShellObj.cone_length == pytest.approx(5.4)
    assert new_cylinder.ShellObj.radius == pytest.approx(new_cylinder.ShellObj.cone_equivalent_radius())


def test_calc_weight_cylinder_uses_frustum_shell_area_for_conical_tuple():
    cylinder = _conical_optimization_object()
    x = cylinder.get_x_opt()

    weight = opt.calc_weight_cylinder(x)

    slant_length = ((6.5 - 4.0) ** 2 + 5.0 ** 2) ** 0.5
    expected = 3.141592653589793 * (4.0 + 6.5) * slant_length * 0.02 * 7850
    assert weight == pytest.approx(expected)


def test_any_constraints_cylinder_tallies_conical_unstiffened_failure():
    cylinder = _conical_optimization_object()

    passed, failure, _x, checks, _candidate = opt.any_constraints_cylinder(
        cylinder.get_x_opt(),
        cylinder,
        init_weight=False,
    )

    assert passed is False
    assert failure == "UF unstiffened conical shell"
    assert checks[1] == 1


def test_stiffened_plate_with_girder_optimization_preserves_and_iterates_girder():
    plate_dict = _with_panel_default(ex.obj_dict)
    girder_dict = _with_panel_default(ex.obj_dict_heavy)
    girder_dict['span'][0] = plate_dict['span'][0]
    girder_dict['spacing'][0] = plate_dict['girder_lg'][0]
    girder_dict['girder_lg'] = [plate_dict['girder_lg'][0], 'm']

    plate = calc.CalcScantlings(plate_dict)
    stiffener = calc.CalcScantlings(plate_dict)
    girder = calc.CalcScantlings(girder_dict)
    main_dict = deepcopy(ex.prescriptive_main_dict)
    main_dict['calculation domain'] = ['Flat plate, stiffened with girder', '']
    obj = calc.AllStructure(Plate=plate, Stiffener=stiffener, Girder=girder, main_dict=main_dict)

    fixed_panel = [
        plate.get_s(),
        plate.get_pl_thk(),
        stiffener.get_web_h(),
        stiffener.get_web_thk(),
        stiffener.get_fl_w(),
        stiffener.get_fl_thk(),
        plate.span,
        girder.girder_lg,
    ]
    lower_bounds = np.array(fixed_panel + [0.4, 0.012, 0.12, 0.012])
    upper_bounds = np.array(fixed_panel + [0.5, 0.012, 0.12, 0.012])
    deltas = np.array([1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 0.1, 0.001, 0.1, 0.001])

    results = opt.run_optmizataion(
        obj,
        lower_bounds,
        upper_bounds,
        lateral_pressure=0.001,
        deltas=deltas,
        algorithm='anysmart',
        const_chk=(False, False, False, False, False, False, False, True, False, True),
        processes=1,
        use_weight_filter=False,
    )

    assert results[0] is not None
    assert results[0].Stiffener is not None
    assert results[0].Girder is not None
    assert results[0].Stiffener.get_web_h() == pytest.approx(stiffener.get_web_h())
    assert results[0].Girder.get_web_h() == pytest.approx(0.4)
    assert results[0].Girder.get_web_thk() == pytest.approx(0.012)


def test_girder_buckling_utilization_rejects_candidate():
    plate_dict = _with_panel_default(ex.obj_dict)
    girder_dict = _with_panel_default(ex.obj_dict_heavy)
    girder_dict['span'][0] = plate_dict['span'][0]
    girder_dict['spacing'][0] = plate_dict['girder_lg'][0]
    girder_dict['girder_lg'] = [plate_dict['girder_lg'][0], 'm']

    plate = calc.CalcScantlings(plate_dict)
    stiffener = calc.CalcScantlings(plate_dict)
    girder = calc.CalcScantlings(girder_dict)
    main_dict = deepcopy(ex.prescriptive_main_dict)
    main_dict['calculation domain'] = ['Flat plate, stiffened with girder', '']
    obj = calc.AllStructure(Plate=plate, Stiffener=stiffener, Girder=girder, main_dict=main_dict)
    weak_girder = [
        plate.get_s(), plate.get_pl_thk(),
        stiffener.get_web_h(), stiffener.get_web_thk(), stiffener.get_fl_w(), stiffener.get_fl_thk(),
        plate.span, girder.girder_lg,
        0.2, 0.01, 0.1, 0.01,
    ]

    result = opt.any_constraints_all(
        weak_girder,
        obj,
        lat_press=0.2,
        init_weight=float('inf'),
        chk=(False, False, False, True, False, False, False, False, False, False),
    )

    assert result[0] is False
    assert result[1] == 'Buckling'
    assert result[3][3] > 1.0


def test_girder_optimization_deactivates_non_prescriptive_buckling_checks():
    assert opt._deactivate_non_prescriptive_girder_buckling(
        (False, False, False, True, False, False, False, True, True, True)
    ) == (False, False, False, True, False, False, False, False, False, False)


def test_weight_calc(opt_input):
    assert opt.calc_weight(opt_input[-1]) == pytest.approx(8243.530164606)


def test_weld_bias_filter_does_not_use_panel_weight(opt_input):
    obj, _, _, lat_press, _, _, _, _ = opt_input
    x = [0.6, 0.01, 0.3, 0.01, 0.1, 0.01, 3.5, 10]
    weld_limit = opt.calc_weld_consumable(x) * 1.01

    result = opt.any_constraints_all(
        x=x,
        obj=obj,
        lat_press=lat_press,
        init_weight=weld_limit,
        chk=(False, False, False, False, False, False, False, False, False, False),
        weld_bias=1.0,
    )

    assert result[0] is True
    assert opt.calc_weight(x) > weld_limit


def test_weld_bias_filter_rejects_by_weld_consumables(opt_input):
    obj, _, _, lat_press, _, _, _, _ = opt_input
    x = [0.6, 0.01, 0.3, 0.01, 0.1, 0.01, 3.5, 10]
    weld_limit = opt.calc_weld_consumable(x) * 0.99

    result = opt.any_constraints_all(
        x=x,
        obj=obj,
        lat_press=lat_press,
        init_weight=weld_limit,
        chk=(False, False, False, False, False, False, False, False, False, False),
        weld_bias=1.0,
    )

    assert result[0] is False
    assert result[1] == 'Weld filter'


def test_weld_length_filter_does_not_use_weld_consumables(monkeypatch, opt_input):
    obj, _, _, lat_press, _, _, _, _ = opt_input
    x = [0.6, 0.01, 0.3, 0.01, 0.1, 0.01, 3.5, 10]

    monkeypatch.setattr(opt, 'calc_weld_length', lambda *args, **kwargs: 10.0)
    monkeypatch.setattr(opt, 'calc_weld_consumable', lambda *args, **kwargs: 1000.0)

    result = opt.any_constraints_all(
        x=x,
        obj=obj,
        lat_press=lat_press,
        init_weight=11.0,
        chk=(False, False, False, False, False, False, False, False, False, False),
        weld_bias=1.0,
        weld_metric='weld_length',
    )

    assert result[0] is True


def test_weld_length_filter_rejects_by_length(monkeypatch, opt_input):
    obj, _, _, lat_press, _, _, _, _ = opt_input
    x = [0.6, 0.01, 0.3, 0.01, 0.1, 0.01, 3.5, 10]

    monkeypatch.setattr(opt, 'calc_weld_length', lambda *args, **kwargs: 10.0)
    monkeypatch.setattr(opt, 'calc_weld_consumable', lambda *args, **kwargs: 1.0)

    result = opt.any_constraints_all(
        x=x,
        obj=obj,
        lat_press=lat_press,
        init_weight=9.0,
        chk=(False, False, False, False, False, False, False, False, False, False),
        weld_bias=1.0,
        weld_metric='Weld length',
    )

    assert result[0] is False
    assert result[1] == 'Weld filter'


def test_cost_filter_uses_weight_and_selected_weld_metric(monkeypatch, opt_input):
    obj, _, _, lat_press, _, _, _, _ = opt_input
    x = [0.6, 0.01, 0.3, 0.01, 0.1, 0.01, 3.5, 10]

    monkeypatch.setattr(opt, 'calc_weight', lambda candidate: 100.0)
    monkeypatch.setattr(opt, 'calc_weld_length', lambda *args, **kwargs: 20.0)
    monkeypatch.setattr(opt, 'calc_weld_consumable', lambda *args, **kwargs: 2000.0)

    result = opt.any_constraints_all(
        x=x,
        obj=obj,
        lat_press=lat_press,
        init_weight=139.0,
        chk=(False, False, False, False, False, False, False, False, False, False),
        weld_metric='Weld length',
        cost_factors={'steel': 1.0, 'weld': 2.0},
    )

    assert result[0] is False
    assert result[1] == 'Cost filter'


def test_cost_objective_calculates_flat_panel_cost(monkeypatch):
    monkeypatch.setattr(opt, 'calc_weight', lambda candidate: 100.0)
    monkeypatch.setattr(opt, 'calc_weld_consumable', lambda *args, **kwargs: 7.0)

    assert opt.calc_flat_objective_value(
        x='candidate',
        cost_factors=(2.0, 3.0),
    ) == pytest.approx(221.0)


def test_cylinder_weld_bias_filter_does_not_use_panel_weight(monkeypatch):
    class FakeCylinder:
        RingStfObj = None
        RingFrameObj = None

    monkeypatch.setattr(opt, 'create_new_cylinder_obj', lambda obj, x, **factors: FakeCylinder())
    monkeypatch.setattr(opt, 'calc_weight_cylinder', lambda x: 1000.0)
    monkeypatch.setattr(
        opt,
        'calc_weld_consumable_cylinder',
        lambda x, include_web_to_flange=False: 10.0,
    )

    result = opt.any_constraints_cylinder(
        x='candidate',
        obj=object(),
        init_weight=11.0,
        chk=(False, False, False, False, False, False, False, False, False, False),
        weld_bias=1.0,
    )

    assert result is None


def test_cylinder_weld_bias_filter_rejects_by_weld_consumables(monkeypatch):
    class FakeCylinder:
        RingStfObj = None
        RingFrameObj = None

        def get_utilization_factors(self, optimizing=False, empty_result_dict=False):
            return {}

    monkeypatch.setattr(opt, 'create_new_cylinder_obj', lambda obj, x, **factors: FakeCylinder())
    monkeypatch.setattr(opt, 'calc_weight_cylinder', lambda x: 1000.0)
    monkeypatch.setattr(
        opt,
        'calc_weld_consumable_cylinder',
        lambda x, include_web_to_flange=False: 10.0,
    )

    result = opt.any_constraints_cylinder(
        x='candidate',
        obj=object(),
        init_weight=9.0,
        chk=(False, False, False, False, False, False, False, False, False, False),
        weld_bias=1.0,
    )

    assert result[0] is False
    assert result[1] == 'Weld filter'


def test_cylinder_weld_length_filter_does_not_use_weld_consumables(monkeypatch):
    class FakeCylinder:
        RingStfObj = None
        RingFrameObj = None

    monkeypatch.setattr(opt, 'create_new_cylinder_obj', lambda obj, x, **factors: FakeCylinder())
    monkeypatch.setattr(opt, 'calc_weight_cylinder', lambda x: 1000.0)
    monkeypatch.setattr(opt, 'calc_weld_length_cylinder', lambda x, include_web_to_flange=False: 10.0)
    monkeypatch.setattr(opt, 'calc_weld_consumable_cylinder', lambda x, include_web_to_flange=False: 1000.0)

    result = opt.any_constraints_cylinder(
        x='candidate',
        obj=object(),
        init_weight=11.0,
        chk=(False, False, False, False, False, False, False, False, False, False),
        weld_bias=1.0,
        weld_metric='weld_length',
    )

    assert result is None


def test_cylinder_weld_length_filter_rejects_by_length(monkeypatch):
    class FakeCylinder:
        RingStfObj = None
        RingFrameObj = None

        def get_utilization_factors(self, optimizing=False, empty_result_dict=False):
            return {}

    monkeypatch.setattr(opt, 'create_new_cylinder_obj', lambda obj, x, **factors: FakeCylinder())
    monkeypatch.setattr(opt, 'calc_weight_cylinder', lambda x: 1000.0)
    monkeypatch.setattr(opt, 'calc_weld_length_cylinder', lambda x, include_web_to_flange=False: 10.0)
    monkeypatch.setattr(opt, 'calc_weld_consumable_cylinder', lambda x, include_web_to_flange=False: 1.0)

    result = opt.any_constraints_cylinder(
        x='candidate',
        obj=object(),
        init_weight=9.0,
        chk=(False, False, False, False, False, False, False, False, False, False),
        weld_bias=1.0,
        weld_metric='Weld length',
    )

    assert result[0] is False
    assert result[1] == 'Weld filter'


def test_cylinder_cost_filter_uses_weight_and_selected_weld_metric(monkeypatch):
    class FakeCylinder:
        RingStfObj = None
        RingFrameObj = None

        def get_utilization_factors(self, optimizing=False, empty_result_dict=False):
            return {}

    monkeypatch.setattr(opt, 'create_new_cylinder_obj', lambda obj, x, **factors: FakeCylinder())
    monkeypatch.setattr(opt, 'calc_weight_cylinder', lambda x: 100.0)
    monkeypatch.setattr(opt, 'calc_weld_length_cylinder', lambda x, include_web_to_flange=False: 20.0)
    monkeypatch.setattr(opt, 'calc_weld_consumable_cylinder', lambda x, include_web_to_flange=False: 2000.0)

    result = opt.any_constraints_cylinder(
        x='candidate',
        obj=object(),
        init_weight=139.0,
        chk=(False, False, False, False, False, False, False, False, False, False),
        weld_metric='Weld length',
        cost_factors={'steel': 1.0, 'weld': 2.0},
    )

    assert result[0] is False
    assert result[1] == 'Cost filter'


def test_cylinder_constraints_request_optimizer_tuple_for_full_cylinder(monkeypatch):
    class FakeCylinder:
        RingStfObj = object()
        RingFrameObj = object()

        def __init__(self):
            self.optimizing_values = []

        def get_utilization_factors(self, optimizing=False, empty_result_dict=False):
            self.optimizing_values.append(optimizing)
            if empty_result_dict:
                return {}
            if optimizing:
                return True, 'Check OK', {}
            return {'Check OK': True}

    fake_cylinder = FakeCylinder()
    monkeypatch.setattr(opt, 'create_new_cylinder_obj', lambda obj, x, **factors: fake_cylinder)
    monkeypatch.setattr(opt, 'calc_weight_cylinder', lambda x: 100.0)

    result = opt.any_constraints_cylinder(
        x='candidate',
        obj=object(),
        init_weight=False,
        chk=(True, False, False, False, False, False, False, False, False, False),
    )

    assert result[0] is True
    assert result[1] == 'Check OK'
    assert fake_cylinder.optimizing_values == [True]


def test_mixed_weld_bias_skips_initial_filter(monkeypatch, opt_input):
    obj, upper_bounds, lower_bounds, lat_press, deltas, _, _, _ = opt_input
    captured = {}

    def fail_get_initial_weight(**kwargs):
        raise AssertionError('mixed weld bias should not use the initial filter')

    def fake_any_smart_loop(*args, **kwargs):
        captured['init_filter'] = args[5]
        captured['processes'] = kwargs['processes']
        captured['weld_bias'] = kwargs['weld_bias']
        return None, None, None, False, []

    monkeypatch.setattr(opt, 'get_initial_weight', fail_get_initial_weight)
    monkeypatch.setattr(opt, 'any_smart_loop', fake_any_smart_loop)

    opt.run_optmizataion(
        obj,
        upper_bounds,
        lower_bounds,
        lat_press,
        deltas,
        algorithm='anysmart',
        use_weight_filter=True,
        weld_bias=0.5,
        processes=1,
    )

    assert captured == {
        'init_filter': float('inf'),
        'processes': 1,
        'weld_bias': 0.5,
    }


def test_run_optimization_forwards_weld_metric_to_flat_algorithms(monkeypatch, opt_input):
    obj, upper_bounds, lower_bounds, lat_press, deltas, _, _, _ = opt_input
    captured = {}

    def fake_any_optimize_loop(*args, **kwargs):
        captured['anydetail'] = kwargs['weld_metric']
        return None, None, None, False, []

    def fake_get_random_result(*args, **kwargs):
        captured['random'] = kwargs['weld_metric']
        return None

    def fake_get_random_result_no_bounds(*args, **kwargs):
        captured['random_no_delta'] = kwargs['weld_metric']
        return None

    monkeypatch.setattr(opt, 'any_optimize_loop', fake_any_optimize_loop)
    monkeypatch.setattr(opt, 'get_random_result', fake_get_random_result)
    monkeypatch.setattr(opt, 'get_random_result_no_bounds', fake_get_random_result_no_bounds)

    for algorithm in ('anydetail', 'random', 'random_no_delta'):
        opt.run_optmizataion(
            obj,
            upper_bounds,
            lower_bounds,
            lat_press,
            deltas,
            algorithm=algorithm,
            use_weight_filter=False,
            weld_bias=1.0,
            weld_metric='Weld length',
        )

    assert captured == {
        'anydetail': 'weld_length',
        'random': 'weld_length',
        'random_no_delta': 'weld_length',
    }


def test_run_optimization_forwards_weld_metric_to_cylinder(monkeypatch, opt_input):
    obj, upper_bounds, lower_bounds, lat_press, deltas, _, _, _ = opt_input
    captured = {}

    def fake_any_smart_loop_cylinder(*args, **kwargs):
        captured['weld_metric'] = kwargs['weld_metric']
        return None, False

    monkeypatch.setattr(opt, 'any_smart_loop_cylinder', fake_any_smart_loop_cylinder)

    opt.run_optmizataion(
        obj,
        upper_bounds,
        lower_bounds,
        lat_press,
        deltas,
        algorithm='anysmart cylinder',
        cylinder=True,
        weld_bias=1.0,
        weld_metric='Weld length',
    )

    assert captured['weld_metric'] == 'weld_length'


def test_run_optimization_dispatches_scipy_de_cylinder(monkeypatch, opt_input):
    obj, upper_bounds, lower_bounds, lat_press, deltas, _, _, _ = opt_input
    captured = {}

    def fake_scipy_de_loop_cylinder(*args, **kwargs):
        captured['called'] = True
        captured['trials'] = kwargs['trials']
        captured['weld_metric'] = kwargs['weld_metric']
        return 'scipy result'

    monkeypatch.setattr(opt, 'scipy_de_loop_cylinder', fake_scipy_de_loop_cylinder)

    result = opt.run_optmizataion(
        obj,
        upper_bounds,
        lower_bounds,
        lat_press,
        deltas,
        algorithm='scipy_de cylinder',
        cylinder=True,
        trials=123,
        weld_metric='Weld length',
    )

    assert result == 'scipy result'
    assert captured == {
        'called': True,
        'trials': 123,
        'weld_metric': 'weld_length',
    }


def test_scipy_de_cylinder_component_candidates_are_snapped_to_grid():
    class FakeInitialCylinder:
        LongStfObj = None

    min_var = [
        [0.02, 2.5, 5.0, 0.6, 4.0, 0.0, 0.0, 0.0],
        [0, 0, 0, 0, 0, 0, 0, 0],
        [0, 0, 0, 0, 0, 0, 0, 0],
        [0, 0, 0, 0, 0, 0, 0, 0],
    ]
    max_var = [
        [0.03, 2.5, 5.0, 0.8, 4.0, 0.0, 0.0, 0.0],
        [0, 0, 0, 0, 0, 0, 0, 0],
        [0, 0, 0, 0, 0, 0, 0, 0],
        [0, 0, 0, 0, 0, 0, 0, 0],
    ]
    deltas = [
        [0.01, 1.0, 1.0, 0.1, 1.0, 1.0, 1.0, 1.0],
        [0.1, 0.1, 0.1, 0.1, 0.1, 0.1, 0.1, 0.1],
        [0.1, 0.1, 0.1, 0.1, 0.1, 0.1, 0.1, 0.1],
        [0.1, 0.1, 0.1, 0.1, 0.1, 0.1, 0.1, 0.1],
    ]

    component_candidates = opt._get_cylinder_component_candidates(
        min_var,
        max_var,
        deltas,
        FakeInitialCylinder(),
    )
    candidate = opt._cylinder_candidate_from_indices([4, 0, 0, 0], component_candidates)

    assert candidate[0][0] == pytest.approx(0.03)
    assert candidate[0][3] == pytest.approx(0.7)
    assert candidate[1] == (0, 0, 0, 0, 0, 0, 0, 0)


def test_scipy_de_cylinder_returns_best_valid_sampled_candidate(monkeypatch):
    class FakeInitialCylinder:
        LongStfObj = None

    class FakeOptimizeResult:
        x = [1, 0, 0, 0]

    min_var = [
        [0.02, 2.5, 5.0, 0.6, 4.0, 0.0, 0.0, 0.0],
        [0, 0, 0, 0, 0, 0, 0, 0],
        [0, 0, 0, 0, 0, 0, 0, 0],
        [0, 0, 0, 0, 0, 0, 0, 0],
    ]
    max_var = [
        [0.03, 2.5, 5.0, 0.6, 4.0, 0.0, 0.0, 0.0],
        [0, 0, 0, 0, 0, 0, 0, 0],
        [0, 0, 0, 0, 0, 0, 0, 0],
        [0, 0, 0, 0, 0, 0, 0, 0],
    ]
    deltas = [
        [0.01, 1.0, 1.0, 0.1, 1.0, 1.0, 1.0, 1.0],
        [0.1, 0.1, 0.1, 0.1, 0.1, 0.1, 0.1, 0.1],
        [0.1, 0.1, 0.1, 0.1, 0.1, 0.1, 0.1, 0.1],
        [0.1, 0.1, 0.1, 0.1, 0.1, 0.1, 0.1, 0.1],
    ]

    def fake_differential_evolution(func, **kwargs):
        assert kwargs['integrality'] == [True, True, True, True]
        assert kwargs['polish'] is False
        assert kwargs['workers'] == 1
        func([0, 0, 0, 0])
        func([1, 0, 0, 0])
        return FakeOptimizeResult()

    def fake_any_constraints_cylinder(candidate, *args):
        if abs(candidate[0][0] - 0.02) < 1e-12:
            return False, 'Rejected', candidate, []
        return True, 'Check OK', candidate, []

    monkeypatch.setattr(opt, 'differential_evolution', fake_differential_evolution)
    monkeypatch.setattr(opt, 'any_constraints_cylinder', fake_any_constraints_cylinder)
    monkeypatch.setattr(opt, 'calc_cylinder_objective_value', lambda candidate, **kwargs: candidate[0][0])
    monkeypatch.setattr(opt, 'calc_weight_cylinder', lambda candidate: candidate[0][0])
    monkeypatch.setattr(opt, 'create_new_cylinder_obj', lambda obj, candidate, **factors: ('created', candidate))

    result = opt.scipy_de_loop_cylinder(
        min_var,
        max_var,
        deltas,
        FakeInitialCylinder(),
        trials=50,
    )

    assert result[0][0] == 'created'
    assert result[0][1][0][0] == pytest.approx(0.03)
    assert any(item[1] == 'Rejected' for item in result[1])


def test_scipy_de_cylinder_records_optimizer_failures(monkeypatch):
    class FakeInitialCylinder:
        LongStfObj = None

    min_var = [
        [0.02, 2.5, 5.0, 0.6, 4.0, 0.0, 0.0, 0.0],
        [0, 0, 0, 0, 0, 0, 0, 0],
        [0, 0, 0, 0, 0, 0, 0, 0],
        [0, 0, 0, 0, 0, 0, 0, 0],
    ]
    max_var = [
        [0.03, 2.5, 5.0, 0.6, 4.0, 0.0, 0.0, 0.0],
        [0, 0, 0, 0, 0, 0, 0, 0],
        [0, 0, 0, 0, 0, 0, 0, 0],
        [0, 0, 0, 0, 0, 0, 0, 0],
    ]
    deltas = [
        [0.01, 1.0, 1.0, 0.1, 1.0, 1.0, 1.0, 1.0],
        [0.1, 0.1, 0.1, 0.1, 0.1, 0.1, 0.1, 0.1],
        [0.1, 0.1, 0.1, 0.1, 0.1, 0.1, 0.1, 0.1],
        [0.1, 0.1, 0.1, 0.1, 0.1, 0.1, 0.1, 0.1],
    ]

    def fake_differential_evolution(*args, **kwargs):
        raise RuntimeError("integrality unsupported")

    monkeypatch.setattr(opt, 'differential_evolution', fake_differential_evolution)

    result = opt.scipy_de_loop_cylinder(
        min_var,
        max_var,
        deltas,
        FakeInitialCylinder(),
        trials=50,
    )

    assert result[3] is False
    assert any("SciPy Differential Evolution failed: integrality unsupported" in item[1] for item in result[4])


def test_run_optimization_dispatches_scipy_de_flat(monkeypatch, opt_input):
    obj, upper_bounds, lower_bounds, lat_press, deltas, _, _, _ = opt_input
    captured = {}

    def fake_scipy_de_loop_flat(*args, **kwargs):
        captured['called'] = True
        captured['trials'] = kwargs['trials']
        captured['weld_metric'] = kwargs['weld_metric']
        return 'flat scipy result'

    monkeypatch.setattr(opt, 'scipy_de_loop_flat', fake_scipy_de_loop_flat)

    result = opt.run_optmizataion(
        obj,
        upper_bounds,
        lower_bounds,
        lat_press,
        deltas,
        algorithm='scipy_de',
        trials=321,
        weld_metric='Weld length',
    )

    assert result == 'flat scipy result'
    assert captured == {
        'called': True,
        'trials': 321,
        'weld_metric': 'weld_length',
    }


def test_scipy_de_flat_component_candidates_are_snapped_to_grid():
    min_var = np.array([0.6, 0.01, 0.3, 0.01, 0.1, 0.01, 3.5, 10.0])
    max_var = np.array([0.7, 0.01, 0.3, 0.01, 0.1, 0.01, 3.5, 10.0])
    deltas = np.array([0.05, 0.005, 0.05, 0.005, 0.05, 0.005])

    candidate_space = opt._get_flat_component_candidates(min_var, max_var, deltas)
    candidate = opt._flat_candidate_from_indices([2, 0, 0, 0, 0, 0, 0, 0], candidate_space)

    assert candidate[0] == pytest.approx(0.7)
    assert candidate[1:] == pytest.approx((0.01, 0.3, 0.01, 0.1, 0.01, 3.5, 10.0))


def test_scipy_de_flat_component_candidates_tolerate_optional_upper_bounds():
    min_var = np.array([0.6, 0.01, 0.3, 0.01, 0.1, 0.01, 3.5, 10.0], dtype=object)
    max_var = np.array([0.6, 0.01, 0.3, 0.01, 0.1, 0.01, None, 10.0], dtype=object)
    deltas = np.array([0.05, 0.005, 0.05, 0.005, 0.05, 0.005])

    candidate_space = opt._get_flat_component_candidates(min_var, max_var, deltas)
    candidate = opt._flat_candidate_from_indices([0, 0, 0, 0, 0, 0, 0, 0], candidate_space)

    assert candidate[6] == pytest.approx(3.5)


def test_scipy_de_flat_returns_best_valid_sampled_candidate(monkeypatch):
    class FakeInitialStructure:
        Stiffener = None
        Plate = type('FakePlate', (), {'mat_factor': 1.15})()

    class FakeOptimizeResult:
        x = [1, 0, 0, 0, 0, 0, 0, 0]

    class FakeCalcObject:
        def __init__(self, candidate):
            self.candidate = candidate

    min_var = np.array([0.6, 0.01, 0.3, 0.01, 0.1, 0.01, 3.5, 10.0])
    max_var = np.array([0.65, 0.01, 0.3, 0.01, 0.1, 0.01, 3.5, 10.0])
    deltas = np.array([0.05, 0.005, 0.05, 0.005, 0.05, 0.005])

    def fake_differential_evolution(func, **kwargs):
        assert kwargs['integrality'] == [True for _ in kwargs['bounds']]
        assert kwargs['polish'] is False
        assert kwargs['workers'] == 1
        func([0, 0, 0, 0, 0, 0, 0, 0])
        func([1, 0, 0, 0, 0, 0, 0, 0])
        return FakeOptimizeResult()

    def fake_any_constraints_all(candidate, *args):
        if abs(candidate[0] - 0.6) < 1e-12:
            return False, 'Rejected', candidate, []
        return True, 'Check OK', candidate, []

    monkeypatch.setattr(opt, 'differential_evolution', fake_differential_evolution)
    monkeypatch.setattr(opt, 'any_constraints_all', fake_any_constraints_all)
    monkeypatch.setattr(opt, 'calc_flat_objective_value', lambda candidate, **kwargs: candidate[0])
    monkeypatch.setattr(opt, 'calc_weight', lambda candidate: candidate[0])
    monkeypatch.setattr(opt, 'create_new_calc_obj', lambda obj, candidate, *args, **kwargs: (FakeCalcObject(candidate), None))

    result = opt.scipy_de_loop_flat(
        min_var,
        max_var,
        deltas,
        FakeInitialStructure(),
        lateral_pressure=1.0,
        trials=50,
        const_chk=(False, False, False, False, False, False, False, False, False, False),
    )

    assert result[0].candidate[0] == pytest.approx(0.65)
    assert result[0].lat_press == pytest.approx(1.0)
    assert result[2] is True
    assert any(item[1] == 'Rejected' for item in result[3])


def test_scipy_de_flat_records_optimizer_failures(monkeypatch):
    class FakeInitialStructure:
        Stiffener = None
        Plate = type('FakePlate', (), {'mat_factor': 1.15})()

    min_var = np.array([0.6, 0.01, 0.3, 0.01, 0.1, 0.01, 3.5, 10.0])
    max_var = np.array([0.65, 0.01, 0.3, 0.01, 0.1, 0.01, 3.5, 10.0])
    deltas = np.array([0.05, 0.005, 0.05, 0.005, 0.05, 0.005])

    def fake_differential_evolution(*args, **kwargs):
        raise RuntimeError("integrality unsupported")

    monkeypatch.setattr(opt, 'differential_evolution', fake_differential_evolution)

    result = opt.scipy_de_loop_flat(
        min_var,
        max_var,
        deltas,
        FakeInitialStructure(),
        lateral_pressure=1.0,
        trials=50,
        const_chk=(False, False, False, False, False, False, False, False, False, False),
    )

    assert result[3] is False
    assert any("SciPy Differential Evolution failed: integrality unsupported" in item[1] for item in result[4])


def test_run_optimization_forwards_cost_factors_to_flat_algorithm(monkeypatch, opt_input):
    obj, upper_bounds, lower_bounds, lat_press, deltas, _, _, _ = opt_input
    captured = {}

    def fake_any_smart_loop(*args, **kwargs):
        captured['cost_factors'] = kwargs['cost_factors']
        return None, None, None, False, []

    monkeypatch.setattr(opt, 'get_initial_weight', lambda **kwargs: 1.0)
    monkeypatch.setattr(opt, 'any_smart_loop', fake_any_smart_loop)

    opt.run_optmizataion(
        obj,
        upper_bounds,
        lower_bounds,
        lat_press,
        deltas,
        algorithm='anysmart',
        cost_factors={'steel': 2.0, 'weld': 3.0},
    )

    assert captured['cost_factors'] == {'steel': 2.0, 'weld': 3.0}


def test_external_excel_puls_sheet_argument_is_removed(opt_input):
    obj, upper_bounds, lower_bounds, lat_press, deltas, fat_obj, fat_press, _ = opt_input

    with pytest.raises(NotImplementedError, match="External Excel-sheet PULS optimization was removed"):
        opt.run_optmizataion(
            obj,
            upper_bounds,
            lower_bounds,
            lat_press,
            deltas,
            puls_sheet="removed-puls.xlsm",
            fatigue_obj=fat_obj,
            fat_press_ext_int=fat_press,
        )


def test_semi_analytical_optimizer_replacement_is_available(opt_input):
    obj, _, _, lat_press, _, _, _, x0 = opt_input

    calc_object_stf = opt.create_new_calc_obj(obj.Stiffener, x0, None)
    calc_object_pl = opt.create_new_calc_obj(obj.Plate, x0, None)
    calc_object = [
        calc.AllStructure(
            Plate=calc_object_pl[0],
            Stiffener=calc_object_stf[0],
            Girder=None,
            main_dict=obj.get_main_properties()['main dict'],
        ),
        calc_object_pl[1],
    ]

    semi_analytical_result = opt._predict_semi_analytical_uf(calc_object, lat_press)

    assert semi_analytical_result[2] == 1
    assert np.isfinite(semi_analytical_result[0])
    assert np.isfinite(semi_analytical_result[1])

    check_ok, check_not_ok = opt.get_filtered_results(
        [x0],
        obj,
        lat_press,
        float('inf'),
        chk=(False, False, False, False, False, False, False, True, False, False),
        processes=1,
    )

    assert len(check_ok) + len(check_not_ok) == 1
    assert (check_ok or check_not_ok)[0][1] in ('Check OK', 'SemiAnalytical')
