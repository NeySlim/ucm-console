// The sections of Administration. A section is one file of this folder that registers itself here; the
// home page's tiles and the tabs read this list, so a section that is not registered is not rendered.
const registered = new Map()

/** Objectives and baselines: the tile's words, for the section that registers under this id. */
export const OBJECTIVES = { id: 'objectives', order: 40, title: 'admin:admin.objectives', text: 'admin:admin.objectivesText' }

/**
 * Adds `{ id, order, title, text, Component }` (title and text are i18n keys; the section answers at
 * /admin/<id>); returns what removes it.
 */
export function registerSection(section) {
  registered.set(section.id, section)
  return () => {
    if (registered.get(section.id) === section) registered.delete(section.id)
  }
}

export function listSections() {
  return [...registered.values()].sort((a, b) => a.order - b.order)
}

export function findSection(id) {
  return registered.get(id) ?? null
}
