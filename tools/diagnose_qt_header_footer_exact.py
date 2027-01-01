"""Temporary CDB diagnostic for the exact 666-collected Quality shard.

The files and ordering come from failed runs 53148714892 and 53159089111.
No production code or mandatory test selection is changed.
"""
from __future__ import annotations

import os
from pathlib import Path
import sys

from scripts.run_tests import _configure_environment
from tools.diagnose_qt_masterlog_shard import _run_debugged_target

SELECTORS = (
    "tests/test_root_readme_scope.py",
    "tests/test_runtime_form_localization_0793.py",
    "tests/test_sample_analysis_dialog.py",
    "tests/test_sample_analysis_dialog_source_language.py",
    "tests/test_selection_export.py",
    "tests/test_selection_interaction.py",
    "tests/test_semantic_binding_propagation.py",
    "tests/test_semantic_channels.py",
    "tests/test_semantic_csv_import.py",
    "tests/test_sensor_catalog.py",
    "tests/test_sensor_catalog_dialog.py",
    "tests/test_session_binding.py",
    "tests/test_short_final_page_header_geometry.py",
    "tests/test_short_tablet_media.py",
    "tests/test_single_file_report_overwrite.py",
    "tests/test_skf_importer.py",
    "tests/test_source_artifacts.py",
    "tests/test_source_language_readiness.py",
    "tests/test_startup_splash.py",
    "tests/test_startup_timing.py",
    "tests/test_stratigraphy_catalog.py",
    "tests/test_stratigraphy_controller.py",
    "tests/test_stratigraphy_description_tracking.py",
    "tests/test_stratigraphy_dialog.py",
    "tests/test_stratigraphy_text_integration_static.py",
    "tests/test_stratigraphy_text_model.py",
    "tests/test_stratigraphy_text_presentation.py",
    "tests/test_stratigraphy_visible_labels.py",
    "tests/test_symbol_small_geometry_0770.py",
    "tests/test_tablet_adaptive_workspace_density.py",
    "tests/test_tablet_camera.py",
    "tests/test_tablet_centered_headers.py",
    "tests/test_tablet_cleanup_and_compact_headers_0752.py",
    "tests/test_tablet_edit_mode_coordinator.py",
    "tests/test_tablet_edit_pipeline.py",
    "tests/test_tablet_gas_segment_mask.py",
    "tests/test_tablet_geology_window_index.py",
    "tests/test_tablet_geometry_cache.py",
    "tests/test_tablet_header_and_plot_contract_0758.py",
    "tests/test_tablet_header_footer_spacing.py",
    "tests/test_tablet_header_layout_and_tooltips_0754.py",
    "tests/test_tablet_header_layout_static.py",
    "tests/test_tablet_interaction_router.py",
    "tests/test_tablet_interval_analysis.py",
    "tests/test_tablet_interval_interaction.py",
    "tests/test_tablet_layout_mutations.py",
    "tests/test_tablet_navigation_coordinator.py",
    "tests/test_tablet_overlay_layers.py",
    "tests/test_tablet_partial_title_refresh_source.py",
    "tests/test_tablet_print_quality.py",
    "tests/test_tablet_print_raster_budget.py",
    "tests/test_tablet_print_shared_vertical_ruler.py",
    "tests/test_tablet_render_state.py",
    "tests/test_tablet_sampling.py",
    "tests/test_tablet_screen_style_0758.py",
    "tests/test_tablet_shared_vertical_ruler.py",
    "tests/test_tablet_single_rebuild_source.py",
    "tests/test_tablet_track_description_borders.py",
    "tests/test_tablet_track_editor_adaptive.py",
    "tests/test_tablet_wob_value_flag.py",
    "tests/test_tabular_import_jobs.py",
    "tests/test_test_runner_contract_0790.py",
    "tests/test_text_presentation.py",
    "tests/test_time_depth_aggregation.py",
    "tests/test_time_depth_aggregation_controller.py",
    "tests/test_time_depth_mapping.py",
    "tests/test_time_depth_mapping_controller.py",
    "tests/test_time_depth_mapping_dialog.py",
    "tests/test_time_display.py",
    "tests/test_time_normalization.py",
    "tests/test_time_to_depth_conversion.py",
    "tests/test_time_to_depth_dialog.py",
    "tests/test_toolbar_adaptation_0766.py",
    "tests/test_toolbar_symbol_regressions_0771.py",
    "tests/test_track_binding_editor.py",
    "tests/test_track_content_editor_dialog.py",
    "tests/test_track_edit_tool.py",
    "tests/test_track_inspector.py",
    "tests/test_track_lifecycle.py",
    "tests/test_track_localizer_contract_0759.py",
)


def main() -> int:
    if not (os.environ.get("GITHUB_ACTIONS") == "true" and os.environ.get("RUNNER_OS") == "Windows"):
        raise RuntimeError("Only run on a disposable Windows Actions runner.")
    if len(SELECTORS) != 80 or any(not Path(name).is_file() for name in SELECTORS):
        raise RuntimeError("Exact captured selectors are missing")
    _configure_environment()
    environment = os.environ.copy()
    environment["_NT_SYMBOL_PATH"] = (
        "srv*" + str(Path(environment["RUNNER_TEMP"]) / "geolog-symbols")
        + "*https://msdl.microsoft.com/download/symbols"
    )
    print("Original source: e38ec0c339e1ee004bd17c5a5c6640e0e70bfed8", flush=True)
    print("CDB replay: 80 unchanged selectors, expected collection 666", flush=True)
    return _run_debugged_target(SELECTORS, environment)


if __name__ == "__main__":
    sys.exit(main())
