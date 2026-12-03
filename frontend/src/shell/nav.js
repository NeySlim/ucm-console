// The rail of the MVP, in its groups; trust map, compliance, campaigns and search are not rendered.
export const NAV = [
  {
    group: 'shell:group.fleet',
    entries: [
      { id: 'overview', to: '/overview', label: 'shell:nav.overview', icon: 'grid' },
      { id: 'instances', to: '/instances', label: 'shell:nav.instances', icon: 'server' },
    ],
  },
  {
    group: 'shell:group.posture',
    entries: [
      { id: 'expiry', to: '/expiry', label: 'shell:nav.expiry', icon: 'clock' },
      { id: 'backups', to: '/backups', label: 'shell:nav.backups', icon: 'archive' },
      { id: 'versions', to: '/versions', label: 'shell:nav.versions', icon: 'layers' },
    ],
  },
  {
    group: 'shell:group.operations',
    entries: [{ id: 'alerts', to: '/alerts', label: 'shell:nav.alerts', icon: 'bell' }],
  },
  {
    group: 'shell:group.evidence',
    entries: [
      { id: 'reports', to: '/reports', label: 'shell:nav.reports', icon: 'file' },
      { id: 'audit', to: '/audit', label: 'shell:nav.audit', icon: 'list' },
    ],
  },
  {
    group: null,
    entries: [{ id: 'admin', to: '/admin', label: 'shell:nav.admin', icon: 'sliders' }],
  },
]
