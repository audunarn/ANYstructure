from pathlib import Path


def test_api_classes_come_from_anybuckling():
    # The input handling and unit conversions have one source, anybuckling.api. Only what is needed for the
    # ML-Numeric method, which ANYbuckling does not have, is defined here.
    import anybuckling.api as source
    from anystruct import api

    assert issubclass(api.FlatStru, source.FlatStru)
    assert issubclass(api.CylStru, source.CylStru)
    assert not [name for name in vars(api.CylStru) if not name.startswith("__")]
    assert {name for name in vars(api.FlatStru) if name.startswith("set_")} == {
        "set_buckling_parameters", "set_ml_buckling_model"}


def test_api_helper_constants_match_anybuckling():
    import anybuckling.helpers as source
    from anystruct import api_helpers

    for name in ("FLAT_STRUCTURE_DOMAINS", "CYLINDER_STRUCTURE_DOMAINS", "FABRICATION_METHODS", "LIMIT_STATE_TYPES",
                 "SUPPORT_TYPES", "FLAT_PRESSURE_SIDES", "BUCKLING_ACCEPTANCE_TYPES"):
        assert getattr(api_helpers, name) == getattr(source, name)
    assert api_helpers.BUCKLING_CALCULATION_METHODS == (
        *source.BUCKLING_CALCULATION_METHODS, "ML-Numeric (PULS based)")


def test_api_exposes_project_file_facade_through_application_services():
    api_source = Path(__file__).resolve().parents[1] / "anystruct" / "api.py"
    source = api_source.read_text(encoding="utf-8")

    assert "ProjectFileCodec" in source
    assert "ProjectHydrationDefaults" in source
    assert "ProjectPersistenceService.load_state_from_path(path)" in source
    assert "ProjectPersistenceService.save_state_to_path(project_state, path)" in source
    assert "ProjectOpenService.open_path(path, hydration_defaults)" in source
    assert "ProjectSaveService.save_path(path, save_input)" in source
