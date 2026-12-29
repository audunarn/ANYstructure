import math

from anybuckling import api as _buckling_api

try:
    from anystruct.calc_structure import *
    from anystruct.calc_loads import *
    import anystruct.helper as hlp
    from anystruct.helper import *
    import anystruct.api_helpers as api_helpers
    from anystruct.project_application import (
        ProjectFileCodec,
        ProjectHydrationDefaults,
        ProjectOpenService,
        ProjectPersistenceService,
        ProjectSaveInput,
        ProjectSaveService,
    )
    from anystruct.project_state import ProjectState
    from anystruct import cone_unit_fault
    from anystruct.report_generator import LetterMaker
    import anystruct.fe_plate_fields as fe_plate_fields
except ModuleNotFoundError:
    # This is due to pyinstaller issues.
    from ANYstructure.anystruct.calc_structure import *
    from ANYstructure.anystruct.calc_loads import *
    import ANYstructure.anystruct.helper as hlp
    from ANYstructure.anystruct.helper import *
    import ANYstructure.anystruct.api_helpers as api_helpers
    from ANYstructure.anystruct.project_application import (
        ProjectFileCodec,
        ProjectHydrationDefaults,
        ProjectOpenService,
        ProjectPersistenceService,
        ProjectSaveInput,
        ProjectSaveService,
    )
    from ANYstructure.anystruct.project_state import ProjectState
    from ANYstructure.anystruct import cone_unit_fault
    from ANYstructure.anystruct.report_generator import LetterMaker
    import ANYstructure.anystruct.fe_plate_fields as fe_plate_fields

ML_NUMERIC_METHOD = 'ML-Numeric (PULS based)'


def _optimize_module():
    try:
        import anystruct.optimize as optimize_module
    except ModuleNotFoundError:
        import ANYstructure.anystruct.optimize as optimize_module
    return optimize_module


def load_project_state(path):
    """Load an ANYstructure project file into canonical project state."""
    state = ProjectPersistenceService.load_state_from_path(path)
    cone_unit_fault.warn(cone_unit_fault.faulty_in_properties(state.shell_structures))
    return state


def save_project_state(project_state, path):
    """Save canonical project state using the supported project-file codec."""
    return ProjectPersistenceService.save_state_to_path(project_state, path)


def open_project(path, hydration_defaults=None):
    """Load and hydrate an ANYstructure project through the application service facade."""
    if hydration_defaults is None:
        hydration_defaults = ProjectHydrationDefaults()
    return ProjectOpenService.open_path(path, hydration_defaults)


def save_project(path, save_input):
    """Create and save project state from a public project save input."""
    return ProjectSaveService.save_path(path, save_input)


def create_fea_result_buckling_session(inp_path, frd_path=None, **kwargs):
    """Scan FE geometry/results and return selectable ANYstructure buckling panels.

    The returned session contains one panel record per discovered buckling field.
    Each panel includes inferred geometry, material defaults, reduced FE stresses,
    optional buckling results, and 2D plot bounds for GUI rendering.
    """

    return fe_plate_fields.create_fea_buckling_session(inp_path, frd_path, **kwargs)


def available_fea_stress_reduction_methods():
    """Return supported FE stress-to-panel interpretation methods."""

    return fe_plate_fields.available_stress_reduction_methods()


def analyze_fea_result_buckling(inp_path, frd_path, **kwargs):
    """Read INP/FRD, infer panels, reduce stresses, and return a serializable summary."""

    return create_fea_result_buckling_session(inp_path, frd_path, **kwargs).summary()


def create_runtime_fea_result_buckling_session(runtime_result, **kwargs):
    """Scan a runtime FEM result and return selectable ANYstructure buckling panels."""

    return fe_plate_fields.create_runtime_fea_buckling_session(runtime_result, **kwargs)


def analyze_runtime_fea_result_buckling(runtime_result, **kwargs):
    """Reduce runtime FEM stresses panel by panel and return a serializable summary."""

    return create_runtime_fea_result_buckling_session(runtime_result, **kwargs).summary()


def import_sesam_fem_model(path, **kwargs):
    """Import a SESAM FEM model through ANYfeSolver."""

    from anyfesolver.sesam_fem.importer import import_sesam_fem

    return import_sesam_fem(path, **kwargs)


def run_sesam_fem_static(path, **kwargs):
    """Import a SESAM FEM model and run the linear FE solver."""

    from anyfesolver import solve_linear
    from anyfesolver.sesam_fem.importer import import_sesam_fem

    imported = import_sesam_fem(path, **kwargs)
    if imported.model is None:
        raise RuntimeError("No model was generated from the FEM file.")

    displacements, solver_info = solve_linear(
        imported.model,
        load_case=None,
        solver_type=kwargs.get("solver_type", "direct"),
        constraint_mode=kwargs.get("constraint_mode", "auto"),
    )

    class _DummySesamStaticRun:
        def __init__(self, sp, ir, disp, si):
            self.source_path = sp
            self.import_result = ir
            self.displacements = disp
            self.solver_info = si

    return _DummySesamStaticRun(str(path), imported, displacements, solver_info)


try:
    from anystruct import solver_feedback as _feedback
    from anystruct.semianalytical_design import with_design_yield as _with_design_yield
except ModuleNotFoundError:
    from ANYstructure.anystruct import solver_feedback as _feedback
    from ANYstructure.anystruct.semianalytical_design import with_design_yield as _with_design_yield


class FlatStru(_buckling_api.FlatStru):
    '''
    API class for all flat plates.\n
    Domains:\n
    1. 'Flat plate, unstiffened'\n
    2. 'Flat plate, stiffened'\n
    3. 'Flat plate, stiffened with girder'\n
    The input and the calculations are those of anybuckling.api.FlatStru. ANYstructure adds the
    'ML-Numeric (PULS based)' method.
    '''
    def __init__(self, calculation_domain: str = None):
        super().__init__(calculation_domain)
        self._ml_buckling_model = None

    def _numeric_ml_required_keys(self, prefix):
        return [
            f"{prefix} validity predictor",
            f"{prefix} validity xscaler",
            f"{prefix} UF reg predictor",
            f"{prefix} UF reg xscaler",
            f"{prefix} UF reg yscaler",
        ]

    def _numeric_ml_buckling_results(self, ml_algo=None):
        self._ensure_puls_defaults()
        op = _optimize_module()
        ml_algo = self._ml_buckling_model if ml_algo is None else ml_algo
        mat_fac = float(self._FlatStructure.Plate.mat_factor)
        prefix = op._get_numeric_pipeline_prefix(self._FlatStructure)
        input_row = op._get_ml_input_for_optimization(self._FlatStructure, self._design_pressure_kpa())
        required_keys = self._numeric_ml_required_keys(prefix)
        missing = [key for key in required_keys if ml_algo is None or key not in ml_algo or ml_algo[key] is None]

        if missing:
            return {
                "method": "ML-Numeric (PULS based)",
                "buckling UF": float("inf"),
                "ultimate UF": float("inf"),
                "buckling UF raw": float("inf"),
                "ultimate UF raw": float("inf"),
                "material factor": mat_fac,
                "pipeline prefix": prefix,
                "input": input_row,
                "error": "Missing numeric ML model(s): " + ", ".join(missing),
                "available": False,
                "valid prediction": None,
                "valid label": "numeric ML unavailable",
                "selected UF": float("inf"),
            }

        try:
            numeric_result = op._predict_numeric_uf_group(
                ml_algo=ml_algo,
                input_rows=[input_row],
                prefix=prefix,
                mat_fac=mat_fac,
            )[0]
            buckling_uf = float(numeric_result[0])
            ultimate_uf = float(numeric_result[1])
            valid_prediction = int(numeric_result[2])
        except Exception as err:
            return {
                "method": "ML-Numeric (PULS based)",
                "buckling UF": float("inf"),
                "ultimate UF": float("inf"),
                "buckling UF raw": float("inf"),
                "ultimate UF raw": float("inf"),
                "material factor": mat_fac,
                "pipeline prefix": prefix,
                "input": input_row,
                "error": str(err),
                "available": False,
                "valid prediction": None,
                "valid label": "numeric ML error",
                "selected UF": float("inf"),
            }

        valid_result = valid_prediction == 1 and math.isfinite(buckling_uf) and math.isfinite(ultimate_uf)
        api_result = {
            "method": "ML-Numeric (PULS based)",
            "buckling UF": buckling_uf if valid_result else float("inf"),
            "ultimate UF": ultimate_uf if valid_result else float("inf"),
            "buckling UF raw": buckling_uf / mat_fac if valid_result else float("inf"),
            "ultimate UF raw": ultimate_uf / mat_fac if valid_result else float("inf"),
            "material factor": mat_fac,
            "pipeline prefix": prefix,
            "input": input_row,
            "error": "",
            "available": True,
            "valid prediction": valid_prediction,
            "valid label": "valid numeric UF predicted" if valid_result else "invalid/NaN UF predicted",
        }
        api_result["selected UF"] = self._selected_buckling_uf(api_result)
        return api_result

    def _semi_analytical_buckling_results(self):
        '''
        The result of anybuckling.api.FlatStru, with 'confidence_reasons' when the confidence is low. Low confidence
        of the solve with fy / gamma_M under pressure counts too. The usage factors are not touched.
        '''
        result = super()._semi_analytical_buckling_results()
        result["confidence_reasons"] = []
        if result.get("valid prediction") != 1:
            return result
        solver = _optimize_module().semi_analytical
        structure = self._FlatStructure
        pressure = self._design_pressure_kpa()
        solves = []
        try:
            if result.get("confidence") == "low":
                solves.append(solver.solve_anystructure_panel(structure, pressure))
            mat_fac = result["material factor"]
            if (hasattr(_buckling_api.FlatStru, "_design_yield_usage_factors") and mat_fac != 1
                    and structure.lat_press * structure._lat_load_factor > 0):
                solves.append(solver.solve_anystructure_panel(_with_design_yield(structure, mat_fac), pressure))
            low, reasons = _feedback.combine_confidence(solves)
        except Exception as err:
            low, reasons = True, [f"The confidence could not be determined: {err}"]
        if low:
            result["confidence"] = "low"
            result["confidence_reasons"] = reasons
        return result

    def set_ml_buckling_model(self, ml_algo):
        """
        Set the numeric ML model/scaler bundle used by the ``ML-Numeric (PULS based)`` method.
        """
        self._ml_buckling_model = ml_algo

    def get_available_buckling_methods(self):
        return api_helpers.BUCKLING_CALCULATION_METHODS

    def get_buckling_results(self, calculation_method: str = None, ml_algo=None):
        '''
        Return buckling results for the active calculation method, see anybuckling.api.FlatStru. ML-Numeric returns
        the same kind of dictionary as SemiAnalytical: buckling/ultimate UF, raw UF, validity and selected UF.

        :param ml_algo: optional numeric ML model/scaler bundle for 'ML-Numeric (PULS based)'
        :return: Buckling results for the selected method
        :rtype: dict
        '''
        calculation_method = self._buckling_method if calculation_method is None else calculation_method
        api_helpers.assert_choice(calculation_method, api_helpers.BUCKLING_CALCULATION_METHODS, 'calculation_method')
        if calculation_method == ML_NUMERIC_METHOD:
            return self._numeric_ml_buckling_results(ml_algo=ml_algo)
        return super().get_buckling_results(calculation_method)

    def set_buckling_parameters(self, calculation_method: str = None, *args, ml_algo=None, **kwargs):
        '''
        The parameters of anybuckling.api.FlatStru.set_buckling_parameters, and in addition:

        :param calculation_method: also 'ML-Numeric (PULS based)'
        :type calculation_method: str
        :param ml_algo: optional numeric ML model/scaler bundle for 'ML-Numeric (PULS based)'
        :type ml_algo: dict
        '''
        method = self._buckling_method if calculation_method is None else calculation_method
        api_helpers.assert_choice(method, api_helpers.BUCKLING_CALCULATION_METHODS, 'calculation_method')
        if 'torsional_buckling_beta' in kwargs and not _feedback.BETA_SUPPORTED:
            raise ValueError(_feedback.BETA_UNSUPPORTED_REASON)
        # ANYbuckling does not know the ML method, so it is given one of its own and the choice is stored here.
        super().set_buckling_parameters(
            api_helpers.BUCKLING_CALCULATION_METHODS[0] if method == ML_NUMERIC_METHOD else method, *args, **kwargs)
        self._buckling_method = method
        if ml_algo is not None:
            self._ml_buckling_model = ml_algo


class CylStru(_buckling_api.CylStru):
    '''
    API class for all cylinder options, see anybuckling.api.CylStru.\n
    Calculation domains are those in api_helpers.CYLINDER_STRUCTURE_DOMAINS.
    '''


if __name__ == '__main__':

    my_cyl = CylStru(calculation_domain='Orthogonally Stiffened shell')
    my_cyl.set_stresses(sasd=-137.557, tQsd=78.2986, shsd=-3.8934)
    my_cyl.set_material(mat_yield=355, emodule=210000, material_factor=1.15, poisson=0.3)
    my_cyl.set_imperfection()
    my_cyl.set_fabrication_method()
    my_cyl.set_end_cap_pressure_included_in_stress()
    my_cyl.set_uls_or_als()
    my_cyl.set_exclude_ring_stiffener()
    my_cyl.set_length_between_girder(val=3300)
    my_cyl.set_panel_spacing(val=680)
    my_cyl.set_shell_geometry(radius=6500,thickness=19, tot_length_of_shell=20000, distance_between_rings=3300)
    my_cyl.set_longitudinal_stiffener(hw=260-28, tw=12, bf=49, tf=28, spacing=680.367)
    my_cyl.set_ring_girder(hw=500, tw=15, bf=200, tf=25, stf_type='T', spacing=3300)
    my_cyl.set_shell_buckling_parmeters()
    for key, val in my_cyl.get_buckling_results().items():
        print(key, val)
    print(my_cyl.get_buckling_results())
    # #
    # my_flat = FlatStru("Flat plate, stiffened with girder")
    # my_flat.set_material(mat_yield=355, emodule=210000, material_factor=1.15, poisson=0.3)
    # my_flat.set_plate_geometry()
    # my_flat.set_stresses(sigma_x1=50, sigma_x2=50, sigma_y1=150, sigma_y2=150, pressure=0.3)
    # my_flat.set_stiffener()
    # my_flat.set_girder()
    # my_flat.set_fixation_parameters()
    my_flat.set_buckling_parameters(calculation_method='DNV-RP-C201 - prescriptive', buckling_acceptance='buckling',
                                    stiffened_plate_effective_aginst_sigy=True)
    # for key, val in my_flat.get_buckling_results().items():
    #     print(key, val)
    #
    # print(my_flat.get_special_provisions_results())






