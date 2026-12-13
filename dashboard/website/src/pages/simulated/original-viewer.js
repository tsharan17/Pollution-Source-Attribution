const originalSections = {
  map: { view: 'geo', kind: 'map', cases: true, timeline: true, title: 'Simulation-derived geographic map' },
  twin: { view: 'map', kind: 'map', cases: true, timeline: true, title: 'Interactive 3D environmental digital twin' },
  devices: { view: 'dev', kind: 'panel', cases: false, timeline: false, title: 'Interactive virtual device monitoring' },
  stm32: { view: 'mcu', kind: 'panel', cases: false, timeline: false, title: 'Interactive STM32 software-in-loop view' },
  documentation: { view: 'build', kind: 'panel', cases: false, timeline: false, title: 'Interactive build and technical documentation' },
  tour: { view: 'map', kind: 'tour', cases: false, timeline: true, title: 'Interactive guided tour of the simulation' },
  accuracy: { view: 'map', kind: 'about', cases: false, timeline: false, title: 'Simulation methodology and accuracy' }
};

const embedStyles = `
html.studio-embed,html.studio-embed body{width:100%;height:100%;overflow:hidden!important}
html.studio-embed body{margin:0!important}
body.studio-embed .hdr{position:absolute;z-index:8;inset:0 0 auto;height:0;display:block!important;overflow:visible;padding:0;border:0;background:transparent;box-shadow:none;pointer-events:none}
body.studio-embed .hdr h1,body.studio-embed .hdr .views,body.studio-embed .hdr .actions{display:none!important}
body.studio-embed .hdr .wx{position:fixed;top:12px;right:316px;z-index:10;margin:0;padding:7px 10px;gap:8px;border:1px solid rgba(40,55,68,.16);border-radius:8px;background:rgba(250,252,253,.88);box-shadow:0 5px 20px rgba(12,25,38,.16);backdrop-filter:blur(12px);pointer-events:auto;color:#17232c}
body.studio-embed .hdr .clock{font-size:18px}
body.studio-embed .hdr #compass{width:29px;height:29px}
body.studio-embed .shell{position:absolute;inset:0;display:grid;gap:8px;padding:8px;min-width:0;min-height:0;pointer-events:none}
body.studio-embed .shell>*{min-width:0;min-height:0;pointer-events:auto}
body.studio-embed .main{min-height:0;pointer-events:none}
body.studio-embed .casebar{margin:0}
body.studio-embed .timeline{margin:0;z-index:3}
body.studio-embed .tour{z-index:4}
body.studio-embed .casebar,body.studio-embed .timeline{border-color:rgba(112,89,178,.35);box-shadow:0 5px 26px rgba(19,16,39,.13)}
body.studio-embed #cases button[aria-selected=true]{background:#322558;color:#fff;border-color:#795be1;box-shadow:0 0 18px rgba(132,99,246,.22)}
body.studio-embed .btn.primary{background:#473178;border-color:#795be1}
body.studio-embed.studio-view-map .shell,body.studio-embed.studio-view-geo .shell{grid-template-rows:auto minmax(0,1fr) auto}
body.studio-embed.studio-view-map #tour,body.studio-embed.studio-view-geo #tour{display:none!important}
body.studio-embed.studio-view-panel .shell,body.studio-embed.studio-view-about .shell{grid-template-rows:minmax(0,1fr)}
body.studio-embed.studio-view-panel .casebar,body.studio-embed.studio-view-panel .timeline,body.studio-embed.studio-view-panel #tour{display:none!important}
body.studio-embed.studio-view-tour .shell{grid-template-rows:minmax(0,1fr) auto auto}
body.studio-embed.studio-view-tour .casebar{display:none!important}
body.studio-embed.studio-view-tour #tour{display:block!important;overflow:auto;margin:0}
body.studio-embed.studio-view-about .casebar,body.studio-embed.studio-view-about .main,body.studio-embed.studio-view-about .timeline,body.studio-embed.studio-view-about #tour{display:none!important}
body.studio-embed.studio-view-about #about{position:absolute;inset:0;z-index:20;display:grid!important;place-items:stretch!important;padding:0;background:transparent}
body.studio-embed.studio-view-about #about[hidden]{display:none!important}
body.studio-embed.studio-view-about #about .box{width:100%;max-width:none;height:100%;max-height:none;overflow:auto;border-radius:0;padding:20px clamp(18px,3vw,34px)}
body.studio-embed.studio-hide-cases .casebar{display:none!important}
body.studio-embed.studio-hide-cases.studio-view-map .shell{grid-template-rows:minmax(0,1fr) auto}
body.studio-embed.studio-control-view-geo .hdr .wx,body.studio-embed.studio-control-view-dev .hdr .wx,body.studio-embed.studio-control-view-mcu .hdr .wx,body.studio-embed.studio-control-view-build .hdr .wx,body.studio-embed.studio-control-view-about .hdr .wx,body.studio-embed.studio-control-view-tour .hdr .wx,body.studio-embed.studio-view-map:not(.studio-hide-cases) .hdr .wx{display:none!important}
@media(max-width:700px){body.studio-embed .shell{gap:5px;padding:5px}body.studio-embed .timeline{gap:5px;padding:6px}body.studio-embed.studio-view-map .casebar,body.studio-embed.studio-view-geo .casebar{max-height:68px;overflow:auto}body.studio-embed .hdr .wx{display:none!important}}
`;

export function renderOriginalViewerFrame(id, overrides = {}) {
  const base = originalSections[id];
  if (!base) return '';
  const cfg = { ...base, ...overrides };
  return `<iframe class="original-section__frame ${cfg.frameClass || ''}" data-studio-view="${cfg.view}" data-studio-kind="${cfg.kind}" data-studio-cases="${cfg.cases ? 'yes' : 'no'}" data-studio-timeline="${cfg.timeline ? 'yes' : 'no'}" data-studio-hide-cases="${cfg.hideCases ? 'yes' : 'no'}" data-studio-open="${cfg.open || ''}" title="${cfg.title}" src="/simulation/index.html?studio=section" loading="eager"></iframe>`;
}

export function renderOriginalViewer(id, overrides = {}) {
  const cfg = { ...originalSections[id], ...overrides };
  if (!originalSections[id]) return '';
  return `<section class="original-section original-section--${id}" aria-label="${cfg.title}">${renderOriginalViewerFrame(id, overrides)}</section>`;
}

export function mountOriginalViewer(frame) {
  if (!frame || frame.dataset.studioMounted === 'yes') return;
  const activate = () => {
    let doc;
    try { doc = frame.contentDocument; } catch { return; }
    if (!doc?.body || !doc.querySelector('#vMap') || doc.documentElement.classList.contains('studio-embed')) return;
    doc.documentElement.classList.add('studio-embed');
    const body = doc.body;
    const kind = frame.dataset.studioKind || 'map';
    body.classList.add('studio-embed', `studio-view-${kind}`, `studio-control-view-${frame.dataset.studioView || 'map'}`);
    if (frame.dataset.studioHideCases === 'yes') body.classList.add('studio-hide-cases');
    let styles = doc.getElementById('studio-section-styles');
    if (!styles) {
      styles = doc.createElement('style');
      styles.id = 'studio-section-styles';
      styles.textContent = embedStyles;
      doc.head.append(styles);
    }
    const tab = ({ map: 'vMap', geo: 'vGeo', dev: 'vDev', mcu: 'vMcu', build: 'vBuild' })[frame.dataset.studioView];
    if (tab) doc.getElementById(tab)?.click();
    if (frame.dataset.studioOpen === 'tour') doc.getElementById('tourBtn')?.click();
    if (frame.dataset.studioOpen === 'about') doc.getElementById('aboutBtn')?.click();
  };
  frame.dataset.studioMounted = 'yes';
  frame.addEventListener('load', activate);
  activate();
}
