from copy import copy, deepcopy
from dataclasses import fields, replace

from geoworkbench.project.masterlog_template_controller import MasterlogTemplateController
from geoworkbench.project.session import ProjectSession


class HeaderCatalogDraft:
    """Isolate a modal header edit without copying well logs or image bytes."""

    def __init__(self, session: ProjectSession) -> None:
        self._source = session
        project = replace(
            session.project,
            masterlog_templates=deepcopy(session.project.masterlog_templates),
            logo_catalog=deepcopy(session.project.logo_catalog),
            wells=dict(session.project.wells),
        )
        self._well = session.current_well
        if self._well is not None:
            well = copy(self._well)
            well.passport = deepcopy(self._well.passport)
            well.language_revisions = dict(self._well.language_revisions)
            project.wells[well.well_id] = well
        self.controller = MasterlogTemplateController(
            replace(session, project=project, image_assets=dict(session.image_assets), dirty=False)
        )

    def commit(self, template_id: str) -> None:
        """Publish only the selected result, keeping the original intact on Save as."""
        draft = self.controller.session
        if not draft.dirty:
            return
        source = self._source
        templates = source.project.masterlog_templates
        result = deepcopy(draft.project.masterlog_templates[template_id])
        if template_id in templates:
            # Existing previews can hold the original template object.
            for field in fields(result):
                setattr(templates[template_id], field.name, getattr(result, field.name))
        else:
            templates[template_id] = result
        if source.project.logo_catalog != draft.project.logo_catalog:
            source.project.logo_catalog = deepcopy(draft.project.logo_catalog)
        source.image_assets.update(draft.image_assets)
        well = draft.current_well
        if self._well is not None and well is not None and self._well.passport != well.passport:
            self._well.passport = deepcopy(well.passport)
            self._well.content_revision = well.content_revision
            self._well.language_revisions = dict(well.language_revisions)
        source.dirty = True
