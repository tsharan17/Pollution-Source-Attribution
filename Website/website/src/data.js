export const livePages = [
  ['dashboard','Live Dashboard','◈'],['map','Geographic Map','⌖'],['spatial','3D Environmental View','◌'],
  ['devices','Device Monitoring','▤'],['attribution','Source Attribution','⌁'],['analytics','Analytics','⌗'],
  ['reports','Reports','▧'],['architecture','System Architecture','⌘']
];
export const simulatedPages = [
  ['dashboard','Simulation Dashboard','◈'],['map','Geographic Map','⌖'],['twin','3D Digital Twin','◌'],
  ['scenarios','Scenario Explorer','◷'],['devices','Virtual Devices','▤'],['attribution','Source Attribution','⌁'],
  ['stm32','STM32 View','⌘'],['documentation','Build & Technical Docs','▧'],['tour','Guided Tour','▷'],
  ['accuracy','About & Accuracy','ⓘ'],['analytics','Analytics & Reports','⌗']
];
export const scenarios = [
  ['weekday','Weekday clear','Clear baseline conditions · routine traffic and urban activity.'],
  ['winter','Winter smog night','Stable night air · elevated accumulation and reduced mixing.'],
  ['crop','Crop-burning season','Regional biomass burning with changing wind transport.'],
  ['duststorm','Pre-monsoon dust storm','High-wind coarse particle event across the model area.'],
  ['fog','Monsoon fog morning','Humid morning conditions with optical sensor fault sensitivity.'],
  ['upset','Industrial upset with sensor faults','Industrial event with injected virtual device faults.']
];
export const categories = ['Vehicle exhaust','Biomass burning','Dust','Industrial','Background'];
export const routeFor = (mode,page) => `/${mode}/${page}`;
export const label = (text,type='SIMULATED') => `<span class="evidence ${type.toLowerCase().replaceAll(' ','-')}">${text}</span>`;
