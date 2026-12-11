import { getLiveState, selectObservation, subscribeLive, POSITION_SOURCE } from '../../live/store.js';

export function renderEnvironmentalScene() {
  return `<section class="env3d-experience" id="live-env3d">
    <div class="env3d-viewport">
      <div class="env3d-renderer" data-env3d-renderer></div>
      <div class="env3d-topbar">
        <div class="env3d-scene-title"><span class="scene-kicker">MOBILE FIELD UNIT / GEOREFERENCED SAMPLE VIEW</span><b>Prototype movement & observations</b><span>Simplified city context · no surveyed building geometry · no continuous pollution surface</span></div>
        <div class="env3d-top-status"><span class="scene-live-indicator"><i></i><b data-env-input-status>NOT CONNECTED</b></span><span class="scene-preview-tag">ONE MOBILE DEVICE</span></div>
        <div class="env3d-camera-tools" aria-label="3D camera controls"><button class="scene-tool" type="button" data-env-action="zoom-out" aria-label="Zoom out">−</button><button class="scene-tool" type="button" data-env-action="zoom-in" aria-label="Zoom in">+</button><button class="scene-tool scene-reset" type="button" data-env-action="reset">Reset view</button><button class="scene-tool" type="button" data-env-action="motion" aria-label="Pause scene motion" aria-pressed="false">Pause motion</button><button class="scene-tool scene-fullscreen" type="button" data-env-action="fullscreen">Fullscreen</button></div>
      </div>
      <div class="env3d-layer-panel scene-glass">
        <div class="scene-panel-heading"><span>GEOGRAPHIC LAYERS</span><b>Single prototype</b></div>
        <label class="scene-layer-row"><input type="checkbox" data-env-layer="city" checked><span class="scene-swatch city-swatch"></span><span>City context</span><b>SIMPLIFIED</b></label>
        <label class="scene-layer-row"><input type="checkbox" data-env-layer="device" checked><span class="scene-swatch device-swatch"></span><span>Current prototype</span><b data-env-device-state>NO FIX</b></label>
        <label class="scene-layer-row"><input type="checkbox" data-env-layer="samples" checked><span class="scene-swatch sample-swatch"></span><span>Sample observations</span><b data-env-sample-count>0</b></label>
        <label class="scene-layer-row"><input type="checkbox" data-env-layer="route" checked><span class="scene-swatch route-swatch"></span><span>Travel route</span><b data-env-route-state>NO ROUTE</b></label>
        <label class="scene-layer-row scene-locked"><input type="checkbox" data-env-layer="sources" disabled><span class="scene-swatch source-swatch"></span><span>Emitter locations</span><b>NOT VERIFIED</b></label>
        <div class="scene-layer-select"><label for="env3d-pollutant">SAMPLE COLOUR</label><select id="env3d-pollutant" data-env-pollutant><option value="pm25UgM3">PM2.5 · µg/m³</option><option value="pm1UgM3">PM1 · µg/m³</option><option value="pm10UgM3">PM10 · µg/m³</option></select></div>
        <div class="scene-mode-picker" role="group" aria-label="Scene mode"><button type="button" data-env-mode="city" aria-pressed="true">City</button><button type="button" data-env-mode="observations" aria-pressed="false">Samples</button><button type="button" data-env-mode="route" aria-pressed="false">Route</button></div>
        <div class="scene-time-control"><label for="env3d-time">SELECT SAMPLE</label><input id="env3d-time" type="range" min="0" max="0" value="0" step="1" data-env-time disabled><output data-env-time-label>No samples</output></div>
        <p class="scene-integrity-note">Points show only a reported position (this node: the laptop’s location, not GPS) or a recorded sample. A colour value belongs to that sample; no surface is interpolated.</p>
      </div>
      <aside class="env3d-detail-panel scene-glass" data-env-detail aria-live="polite">
        <div class="scene-panel-heading"><span>SELECTED FIELD RECORD</span><b data-env-object-status>NO LIVE INPUT</b></div>
        <div class="scene-selection-symbol" data-env-symbol aria-hidden="true"><i></i></div>
        <h2 data-env-object-title>No observation selected</h2>
        <p data-env-object-description>Connect a verified telemetry feed or load an explicitly marked test fixture to place this mobile unit and its observations.</p>
        <div class="scene-detail-grid"><div><span>COORDINATES</span><b data-env-coordinates>NOT PROVIDED</b></div><div><span>POSITION SOURCE</span><b data-env-gps-quality>NOT PROVIDED</b></div><div><span>TIME</span><b data-env-time-detail>—</b></div><div><span>PM2.5</span><b data-env-pm-detail>—</b></div></div>
        <div class="scene-source-note"><span class="source-empty-dot"></span><span><b>Emitter locations</b><small>Not inferred from sample GPS</small></span></div>
      </aside>
      <div class="env3d-bottomline"><div class="scene-palette-legend" data-env-legend hidden><span data-env-legend-title>PM2.5 · SAMPLE VALUES</span><div><i></i><i></i><i></i><i></i><i></i></div><small>Lower observed value <b>→</b> Higher observed value</small></div><div class="scene-gesture-hint"><span>DRAG TO ORBIT</span><i></i><span>RIGHT-DRAG TO PAN</span><i></i><span>SCROLL TO ZOOM</span></div><div class="scene-scale"><i></i><span>LOCAL VIEW · NOT TO SCALE</span></div></div>
      <div class="env3d-error" data-env-error hidden>3D rendering is unavailable in this browser. Live telemetry remains unchanged.</div>
    </div>
    <div class="env3d-evidence-strip"><span><i class="evidence-pulse"></i> PROTOTYPE <b data-env-evidence>NOT CONNECTED</b></span><span>POSITION <b data-env-position-evidence>NO VALID FIX</b></span><span>OBSERVATIONS <b data-env-history-evidence>0 LOCATION-LINKED SAMPLES</b></span><span>SPATIAL SURFACE <b>NOT ESTIMATED · INSUFFICIENT COVERAGE</b></span></div>
  </section>`;
}

export function mountEnvironmentalScene(root) {
  if (!root) return { update() {}, destroy() {} };
  let disposed = false, cleanup = () => {}, updateScene = () => {};
  const update = state => updateScene(state);
  const fail = () => { if (!disposed) root.querySelector('[data-env-error]')?.removeAttribute('hidden'); };
  Promise.all([import('three'), import('three/addons/controls/OrbitControls.js')])
    .then(([THREE, controlsModule]) => {
      if (disposed || !root.isConnected) return;
      const sceneApi = buildScene(root, THREE, controlsModule.OrbitControls, getLiveState());
      cleanup = sceneApi.destroy; updateScene = sceneApi.update; updateScene(getLiveState());
    }).catch(fail);
  const unsubscribe = subscribeLive(update);
  return { update, destroy() { disposed = true; unsubscribe(); cleanup(); } };
}

function buildScene(root, THREE, OrbitControls, initialState) {
  const host = root.querySelector('[data-env3d-renderer]');
  if (!host) return { update() {}, destroy() {} };
  const reduced = matchMedia('(prefers-reduced-motion: reduce)').matches;
  const ui = { city: true, device: true, samples: true, route: true, mode: 'city', pollutant: 'pm25UgM3', paused: reduced, visible: true, disposed: false };
  const scene = new THREE.Scene(); scene.background = new THREE.Color('#071521'); scene.fog = new THREE.FogExp2('#071521', .021);
  const camera = new THREE.PerspectiveCamera(40, 1, .1, 160); camera.position.set(20, 17, 24);
  const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: false, powerPreference: 'low-power' });
  renderer.setPixelRatio(Math.min(devicePixelRatio || 1, 1.5)); renderer.outputColorSpace = THREE.SRGBColorSpace; renderer.toneMapping = THREE.ACESFilmicToneMapping; renderer.toneMappingExposure = 1.22;
  renderer.shadowMap.enabled = true; renderer.shadowMap.type = THREE.PCFSoftShadowMap; renderer.domElement.className = 'env3d-canvas';
  renderer.domElement.setAttribute('aria-label', 'Interactive local 3D view of one mobile prototype, its GPS fixes, sample observations and traveled route. City geometry is simplified and not to scale.'); renderer.domElement.tabIndex = 0; host.replaceChildren(renderer.domElement);
  scene.add(new THREE.HemisphereLight('#bce9ff', '#112a33', 2.0));
  const keyLight = new THREE.DirectionalLight('#a5ffe8', 3.2); keyLight.position.set(-12, 20, 15); keyLight.castShadow = true; keyLight.shadow.mapSize.set(1024, 1024); scene.add(keyLight);
  const coolLight = new THREE.PointLight('#238ee2', 26, 45); coolLight.position.set(10, 9, -8); scene.add(coolLight);
  const greenLight = new THREE.PointLight('#19d5a1', 20, 38); greenLight.position.set(-10, 7, -8); scene.add(greenLight);

  const ground = new THREE.Mesh(new THREE.PlaneGeometry(34, 34), new THREE.MeshStandardMaterial({ color: '#122932', roughness: .92, metalness: .08 })); ground.rotation.x = -Math.PI / 2; ground.position.y = -.12; ground.receiveShadow = true; scene.add(ground);
  const grid = new THREE.GridHelper(34, 34, '#48d6c4', '#264854'); grid.position.y = -.09; grid.material.transparent = true; grid.material.opacity = .21; scene.add(grid);
  const roads = new THREE.Group();
  const roadMat = new THREE.MeshStandardMaterial({ color: '#1e3743', roughness: .86, metalness: .12, emissive: '#061a24', emissiveIntensity: .7 });
  for (const line of [-12, -6, 0, 6, 12]) { const a = new THREE.Mesh(new THREE.BoxGeometry(30,.035,1.2),roadMat);a.position.set(0,-.025,line);roads.add(a);const b=new THREE.Mesh(new THREE.BoxGeometry(1.2,.036,30),roadMat);b.position.set(line,-.023,0);roads.add(b); }
  scene.add(roads);
  let seed = 91; const random = () => ((seed = seed * 16807 % 2147483647) / 2147483647);
  const buildings = [], buildingGeometry = new THREE.BoxGeometry(1,1,1), buildingMaterial = new THREE.MeshStandardMaterial({ color:'#5ed8ce',roughness:.62,metalness:.16,emissive:'#0c464a',emissiveIntensity:.48 });
  for(let x=-7;x<=7;x++)for(let z=-7;z<=7;z++){if(x%3===0||z%3===0||random()<.12)continue;buildings.push({x:x*1.65,z:z*1.65,w:1.02+random()*.48,d:1.02+random()*.48,h:1.1+Math.pow(random(),1.6)*7.8,tint:random()})}
  const buildingMesh=new THREE.InstancedMesh(buildingGeometry,buildingMaterial,buildings.length);buildingMesh.castShadow=true;buildingMesh.receiveShadow=true;
  const transform=new THREE.Object3D(),palette=['#38c9b6','#3dadd8','#617bdf','#67dac7','#a2e86d'];
  buildings.forEach((b,i)=>{transform.position.set(b.x,b.h/2,b.z);transform.scale.set(b.w,b.h,b.d);transform.updateMatrix();buildingMesh.setMatrixAt(i,transform.matrix);buildingMesh.setColorAt(i,new THREE.Color(palette[Math.floor(b.tint*palette.length)]))});scene.add(buildingMesh);
  const treeGeometry=new THREE.ConeGeometry(.46,1.35,7),treeMaterial=new THREE.MeshStandardMaterial({color:'#36c993',roughness:.8,emissive:'#06382c',emissiveIntensity:.34}),trees=new THREE.InstancedMesh(treeGeometry,treeMaterial,42);trees.castShadow=true;
  for(let i=0;i<42;i++){const x=(i%7-3)*3.9+(i%2)*.8,z=(Math.floor(i/7)-2.5)*3.4;transform.position.set(x,.62,z);transform.scale.setScalar(.65+(i%3)*.14);transform.updateMatrix();trees.setMatrixAt(i,transform.matrix)}scene.add(trees);
  const cityGroup=new THREE.Group();cityGroup.add(ground,grid,roads,buildingMesh,trees);scene.add(cityGroup);

  const dataGroup=new THREE.Group();scene.add(dataGroup);
  const deviceGroup=new THREE.Group();dataGroup.add(deviceGroup);
  const devicePoleMat=new THREE.MeshStandardMaterial({color:'#526e78',metalness:.62,roughness:.3}),deviceHeadMat=new THREE.MeshStandardMaterial({color:'#a5fff0',emissive:'#17ddb9',emissiveIntensity:2.4,roughness:.24});
  const pole=new THREE.Mesh(new THREE.CylinderGeometry(.07,.11,1.08,8),devicePoleMat);pole.position.y=.54;pole.castShadow=true;deviceGroup.add(pole);
  const head=new THREE.Mesh(new THREE.BoxGeometry(.48,.27,.38),deviceHeadMat);head.position.y=1.18;head.castShadow=true;deviceGroup.add(head);
  const beacon=new THREE.Mesh(new THREE.SphereGeometry(.12,12,8),new THREE.MeshBasicMaterial({color:'#eafffb'}));beacon.position.set(.12,1.4,.08);deviceGroup.add(beacon);
  const beaconRing=new THREE.Mesh(new THREE.TorusGeometry(.48,.025,6,28),new THREE.MeshBasicMaterial({color:'#59ffe0',transparent:true,opacity:.78}));beaconRing.rotation.x=Math.PI/2;beaconRing.position.y=.04;deviceGroup.add(beaconRing);
  const deviceHit=new THREE.Mesh(new THREE.SphereGeometry(.85,8,6),new THREE.MeshBasicMaterial({transparent:true,opacity:0,depthWrite:false}));deviceHit.position.y=.72;deviceHit.userData.kind='device';deviceGroup.add(deviceHit);deviceGroup.visible=false;
  const sampleGroup=new THREE.Group();dataGroup.add(sampleGroup);const sampleObjects=new Map();let routeLine=null;
  const selectionRing=new THREE.Mesh(new THREE.TorusGeometry(.72,.045,8,36),new THREE.MeshBasicMaterial({color:'#e8fff8',transparent:true,opacity:.9}));selectionRing.rotation.x=Math.PI/2;selectionRing.visible=false;scene.add(selectionRing);

  const controls=new OrbitControls(camera,renderer.domElement);controls.target.set(0,1.8,0);controls.enableDamping=true;controls.dampingFactor=.055;controls.minDistance=14;controls.maxDistance=42;controls.maxPolarAngle=Math.PI*.47;controls.mouseButtons.RIGHT=THREE.MOUSE.PAN;controls.autoRotate=!reduced;controls.autoRotateSpeed=.24;if(reduced)controls.enableRotate=false;
  const title=root.querySelector('[data-env-object-title]'),description=root.querySelector('[data-env-object-description]'),status=root.querySelector('[data-env-object-status]'),coordinates=root.querySelector('[data-env-coordinates]'),gpsQuality=root.querySelector('[data-env-gps-quality]'),timeDetail=root.querySelector('[data-env-time-detail]'),pmDetail=root.querySelector('[data-env-pm-detail]'),evidence=root.querySelector('[data-env-evidence]'),positionEvidence=root.querySelector('[data-env-position-evidence]'),historyEvidence=root.querySelector('[data-env-history-evidence]'),inputStatus=root.querySelector('[data-env-input-status]'),deviceState=root.querySelector('[data-env-device-state]'),sampleCount=root.querySelector('[data-env-sample-count]'),routeState=root.querySelector('[data-env-route-state]'),legend=root.querySelector('[data-env-legend]'),legendTitle=root.querySelector('[data-env-legend-title]'),slider=root.querySelector('[data-env-time]'),sliderLabel=root.querySelector('[data-env-time-label]');
  const raycaster=new THREE.Raycaster(),pointer=new THREE.Vector2();let currentState=initialState,selectedKind=null,selectedId=null,frame=0,raf=0,lastFrame=0,width=0,height=0,visible=true,pointerDown=null,elapsed=0;
  if(reduced){const motion=root.querySelector('[data-env-action="motion"]');motion.textContent='Motion reduced';motion.disabled=true;motion.setAttribute('aria-pressed','true')}
  const pointOf=(position,origin)=>{if(!position||!origin)return null;const latitudeScale=111_320,longitudeScale=111_320*Math.cos(origin.latitudeDeg*Math.PI/180);const x=Math.max(-13,Math.min(13,(position.longitudeDeg-origin.longitudeDeg)*longitudeScale/30));const z=Math.max(-13,Math.min(13,-(position.latitudeDeg-origin.latitudeDeg)*latitudeScale/30));return{x,z}};
  const sampleColor=(value,values)=>{if(value==null)return '#9ab0bb';const finite=values.filter(Number.isFinite),min=Math.min(...finite),max=Math.max(...finite),ratio=max===min?.5:(value-min)/(max-min);return ratio<.25?'#40d6c4':ratio<.5?'#7cde8e':ratio<.75?'#f0cf67':'#fb8c76'};
  const selectedSample=()=>currentState.observations.find(item=>item.id===selectedId)||null;
  const setInspector=(kind,id)=>{
    selectedKind=kind;selectedId=id;const item=kind==='sample'?selectedSample():null,device=currentState.currentPosition;
    root.querySelectorAll('[data-env-time]');
    root.querySelectorAll('[data-env-mode]').forEach(button=>button.setAttribute('aria-pressed',String(button.dataset.envMode===ui.mode)));
    if(item){const isFixture=item.provenance==='TEST_FIXTURE';title.textContent=item.id;description.textContent=`${isFixture?'Synthetic integration test sample. ':'Location-linked sample window.'} The position (laptop location) describes where the node sampled. Any source category is a model prediction, not a verified emitter location.`;status.textContent=isFixture?'TEST FIXTURE':item.quality;coordinates.textContent=`${item.gps.latitudeDeg.toFixed(5)}, ${item.gps.longitudeDeg.toFixed(5)}`;gpsQuality.textContent=`${(POSITION_SOURCE[item.gps.source]||'POSITION')}${item.gps.accuracyM==null?'':` · ±${item.gps.accuracyM.toFixed(0)} m`}`;timeDetail.textContent=new Date(item.timestamp).toLocaleString();pmDetail.textContent=item.pm[ui.pollutant]==null?'—':`${item.pm[ui.pollutant].toFixed(1)} µg/m³`;}
    else if(kind==='device'&&device){title.textContent='PolSo-19 mobile prototype';description.textContent='One physical prototype is represented by its latest reported position (the laptop’s location, not GPS). The city blocks are simplified context and are not mapped building geometry.';status.textContent=currentState.evidence==='TEST_FIXTURE'?'TEST FIXTURE':currentState.gpsStatus;coordinates.textContent=`${device.latitudeDeg.toFixed(5)}, ${device.longitudeDeg.toFixed(5)}`;gpsQuality.textContent=`${(POSITION_SOURCE[device.source]||'POSITION')}${device.accuracyM==null?'':` · ±${device.accuracyM.toFixed(0)} m`}`;timeDetail.textContent=new Date(device.timestamp).toLocaleString();pmDetail.textContent='Select a sample for its PM values';}
    else {title.textContent='No observation selected';description.textContent=currentState.evidence==='TEST_FIXTURE'?'A synthetic test route is displayed. These coordinates do not represent the prototype’s location.':'A sample is recorded only from complete PM measurements paired with a valid GPS fix and explicit sample time window.';status.textContent=currentState.evidence==='TEST_FIXTURE'?'TEST FIXTURE':currentState.freshness==='STALE DATA'?'STALE DATA':'NOT CONNECTED';coordinates.textContent=device?'Last valid fix retained':'NOT PROVIDED';gpsQuality.textContent=device?currentState.gpsStatus:'NO VALID FIX';timeDetail.textContent=device?new Date(device.timestamp).toLocaleString():'—';pmDetail.textContent='—';}
    root.querySelector('[data-env-symbol]')?.classList.toggle('is-selected',Boolean(item||kind==='device'));
    const ringTarget=item?pointOf(item.gps,currentState.route[0]||item.gps):kind==='device'&&device?pointOf(device,currentState.route[0]||device):null;
    if(ringTarget){selectionRing.position.set(ringTarget.x,.06,ringTarget.z);selectionRing.visible=true}else selectionRing.visible=false;
  };
  const redrawData=state=>{
    state={...state,observations:state.observations.filter(item=>item.gps)};currentState=state;const observations=state.observations,origin=state.route[0]||state.currentPosition||null,values=observations.map(item=>item.pm[ui.pollutant]).filter(Number.isFinite);
    if(state.selectedObservationId&&observations.some(item=>item.id===state.selectedObservationId)){selectedKind='sample';selectedId=state.selectedObservationId}
    deviceGroup.visible=Boolean(ui.device&&state.currentPosition&&origin);if(deviceGroup.visible){const p=pointOf(state.currentPosition,origin);deviceGroup.position.set(p.x,0,p.z)}
    const ids=new Set(observations.map(item=>item.id));for(const [id,object]of sampleObjects)if(!ids.has(id)){sampleGroup.remove(object.group);object.group.traverse(o=>{o.geometry?.dispose?.();if(Array.isArray(o.material))o.material.forEach(m=>m.dispose());else o.material?.dispose?.()});sampleObjects.delete(id)}
    for(const item of observations){let entry=sampleObjects.get(item.id);if(!entry){const group=new THREE.Group(),base=new THREE.Mesh(new THREE.CylinderGeometry(.12,.16,.08,16),new THREE.MeshStandardMaterial({color:sampleColor(item.pm[ui.pollutant],values),emissive:sampleColor(item.pm[ui.pollutant],values),emissiveIntensity:.7}));base.position.y=.07;group.add(base);const stem=new THREE.Mesh(new THREE.CylinderGeometry(.035,.035,.58,8),new THREE.MeshStandardMaterial({color:'#d5fff7',emissive:'#49e4ca',emissiveIntensity:.5}));stem.position.y=.39;group.add(stem);const halo=new THREE.Mesh(new THREE.TorusGeometry(.35,.025,6,26),new THREE.MeshBasicMaterial({color:'#83ffdf'}));halo.rotation.x=Math.PI/2;halo.position.y=.035;group.add(halo);const hit=new THREE.Mesh(new THREE.SphereGeometry(.6,8,6),new THREE.MeshBasicMaterial({transparent:true,opacity:0,depthWrite:false}));hit.position.y=.45;hit.userData.kind='sample';hit.userData.id=item.id;group.add(hit);sampleGroup.add(group);entry={group,base,hit};sampleObjects.set(item.id,entry)}const p=pointOf(item.gps,origin||item.gps);entry.group.position.set(p.x,0,p.z);const color=sampleColor(item.pm[ui.pollutant],values);entry.base.material.color.set(color);entry.base.material.emissive.set(color);entry.hit.userData.id=item.id;entry.group.visible=ui.samples&&(['observations','route'].includes(ui.mode)||ui.mode==='city');}
    if(routeLine){sampleGroup.remove(routeLine);routeLine.geometry.dispose();routeLine.material.dispose();routeLine=null}
    if(state.route.length>1){const points=state.route.map(point=>{const p=pointOf(point,origin);return new THREE.Vector3(p.x,.12,p.z)});routeLine=new THREE.Line(new THREE.BufferGeometry().setFromPoints(points),new THREE.LineDashedMaterial({color:state.evidence==='TEST_FIXTURE'?'#a995ff':'#63e6ce',dashSize:.35,gapSize:.18,linewidth:1.5}));routeLine.computeLineDistances();routeLine.visible=ui.route&&ui.mode!=='city';sampleGroup.add(routeLine)}
    cityGroup.visible=ui.city;deviceGroup.visible=Boolean(ui.device&&state.currentPosition&&origin);sampleGroup.visible=(ui.samples&&ui.mode!=='city')||(ui.route&&ui.mode==='route');
    if(ui.mode==='city')sampleGroup.visible=ui.route&&Boolean(routeLine);if(routeLine)routeLine.visible=ui.route&&ui.mode!=='city';for(const entry of sampleObjects.values())entry.group.visible=ui.samples&&ui.mode!=='city';
    const badge=state.evidence==='TEST_FIXTURE'?'TEST FIXTURE':state.evidence==='LIVE_MEASURED'?'LIVE MEASURED':'NOT CONNECTED';inputStatus.textContent=badge;evidence.textContent=badge;positionEvidence.textContent=state.currentPosition?state.gpsStatus:'NO VALID FIX';historyEvidence.textContent=`${observations.length} LOCATION-LINKED SAMPLE${observations.length===1?'':'S'}`;deviceState.textContent=state.currentPosition?state.gpsStatus:'NO FIX';sampleCount.textContent=String(observations.length);routeState.textContent=state.route.length>1?`${state.route.length} FIXES`:'NO ROUTE';
    legend.hidden=observations.length===0;legendTitle.textContent=`${ui.pollutant==='pm25UgM3'?'PM2.5':ui.pollutant==='pm1UgM3'?'PM1':'PM10'} · OBSERVED SAMPLES`;
    slider.disabled=observations.length===0;slider.max=String(Math.max(0,observations.length-1));if(observations.length){const index=Math.max(0,observations.findIndex(item=>item.id===state.selectedObservationId));slider.value=String(index);sliderLabel.textContent=new Date(observations[index]?.timestamp||observations.at(-1).timestamp).toLocaleString()}else{slider.value='0';sliderLabel.textContent='No samples'}
    if(selectedId&&observations.some(item=>item.id===selectedId))setInspector('sample',selectedId);else if(selectedKind==='device'&&state.currentPosition)setInspector('device',null);else setInspector(null,null);
    requestRender();
  };
  let viewWidth=0,viewHeight=0;
  const resize=()=>{const rect=host.getBoundingClientRect();viewWidth=rect.width;viewHeight=rect.height;if(!viewWidth||!viewHeight)return;renderer.setSize(viewWidth,viewHeight,false);camera.aspect=viewWidth/viewHeight;camera.updateProjectionMatrix();if(viewWidth<680&&!root.dataset.mobileFramed){controls.minDistance=17;camera.position.multiplyScalar(1.18);root.dataset.mobileFramed='yes'}requestRender()};
  const renderFrame=stamp=>{raf=0;if(ui.disposed||!visible||document.hidden||!viewWidth||!viewHeight)return;const delta=lastFrame?Math.min(.06,(stamp-lastFrame)/1000):0;lastFrame=stamp;if(!ui.paused&&!reduced)elapsed+=delta;controls.autoRotate=!ui.paused&&!reduced;controls.update();renderer.domElement.dataset.cameraOrbit=controls.getAzimuthalAngle().toFixed(3);renderer.domElement.dataset.cameraDistance=camera.position.distanceTo(controls.target).toFixed(2);renderer.domElement.dataset.cameraTarget=`${controls.target.x.toFixed(2)},${controls.target.y.toFixed(2)},${controls.target.z.toFixed(2)}`;beacon.scale.setScalar(.86+Math.sin(elapsed*2.1)*.12);beaconRing.scale.setScalar(.82+Math.sin(elapsed*1.4)*.12);renderer.render(scene,camera);if(!ui.paused&&!reduced)raf=requestAnimationFrame(renderFrame)};
  const requestRender=()=>{if(!raf&&visible&&!document.hidden&&!ui.disposed)raf=requestAnimationFrame(renderFrame)};
  const onControlChange=()=>{if(ui.paused||reduced)requestRender()};controls.addEventListener('change',onControlChange);
  const onClick=event=>{const target=event.target.closest('[data-env-action]');if(!target)return;const action=target.dataset.envAction;if(action==='zoom-in'||action==='zoom-out'){const direction=camera.position.clone().sub(controls.target),factor=action==='zoom-in'?1/1.18:1.18,distance=THREE.MathUtils.clamp(direction.length()*factor,controls.minDistance,controls.maxDistance);camera.position.copy(controls.target).add(direction.setLength(distance));controls.update()}if(action==='reset'){camera.position.set(20,17,24);controls.target.set(0,1.8,0);controls.update();selectedKind=null;selectedId=null;setInspector(null,null)}if(action==='motion'){ui.paused=!ui.paused;target.textContent=ui.paused?'Resume motion':'Pause motion';target.setAttribute('aria-pressed',String(ui.paused));if(!ui.paused)requestRender()}if(action==='fullscreen'){if(document.fullscreenElement===root)document.exitFullscreen?.();else if(root.requestFullscreen)root.requestFullscreen().catch(()=>root.classList.toggle('env3d-expanded'));else root.classList.toggle('env3d-expanded')}requestRender()};
  const onPointerDown=event=>{pointerDown={x:event.clientX,y:event.clientY}};
  const onCanvasClick=event=>{if(!pointerDown||Math.hypot(event.clientX-pointerDown.x,event.clientY-pointerDown.y)>5){pointerDown=null;return}pointerDown=null;const rect=renderer.domElement.getBoundingClientRect();pointer.x=((event.clientX-rect.left)/rect.width)*2-1;pointer.y=-((event.clientY-rect.top)/rect.height)*2+1;raycaster.setFromCamera(pointer,camera);const hits=raycaster.intersectObjects([deviceHit,...[...sampleObjects.values()].map(entry=>entry.hit)],false);const hit=hits[0];if(hit?.object.userData.kind==='sample'){selectObservation(hit.object.userData.id);selectedKind='sample';selectedId=hit.object.userData.id;setInspector('sample',selectedId)}else if(hit?.object.userData.kind==='device'){selectedKind='device';selectedId=null;setInspector('device',null)}else{selectedKind=null;selectedId=null;selectObservation(null);setInspector(null,null)}requestRender()};
  const onLayer=event=>{const input=event.target.closest('[data-env-layer]');if(!input||input.disabled)return;ui[input.dataset.envLayer]=input.checked;redrawData(currentState)};
  const onMode=event=>{const button=event.target.closest('[data-env-mode]');if(!button)return;ui.mode=button.dataset.envMode;root.querySelectorAll('[data-env-mode]').forEach(item=>item.setAttribute('aria-pressed',String(item===button)));redrawData(currentState)};
  const onPollutant=event=>{const input=event.target.closest('[data-env-pollutant]');if(!input)return;ui.pollutant=input.value;redrawData(currentState)};
  const onTime=event=>{if(event.target!==slider)return;const item=currentState.observations[Number(slider.value)];if(item){selectObservation(item.id);selectedKind='sample';selectedId=item.id;setInspector('sample',item.id)}};
  const onVisibility=()=>{visible=!document.hidden;lastFrame=0;if(visible)requestRender();else{cancelAnimationFrame(raf);raf=0}};
  const resizeObserver=new ResizeObserver(resize);resizeObserver.observe(host);const intersection=new IntersectionObserver(entries=>{visible=(entries[0]?.isIntersecting??true)&&!document.hidden;if(visible)requestRender();else{cancelAnimationFrame(raf);raf=0}});intersection.observe(root);
  root.addEventListener('click',onClick);root.addEventListener('click',onMode);root.addEventListener('change',onLayer);root.addEventListener('change',onPollutant);root.addEventListener('input',onTime);renderer.domElement.addEventListener('pointerdown',onPointerDown);renderer.domElement.addEventListener('click',onCanvasClick);document.addEventListener('visibilitychange',onVisibility);
  const onResize=()=>resize();window.addEventListener('resize',onResize);resize();setInspector(null,null);redrawData(initialState);
  return {update:redrawData,destroy(){ui.disposed=true;cancelAnimationFrame(raf);resizeObserver.disconnect();intersection.disconnect();root.removeEventListener('click',onClick);root.removeEventListener('click',onMode);root.removeEventListener('change',onLayer);root.removeEventListener('change',onPollutant);root.removeEventListener('input',onTime);renderer.domElement.removeEventListener('pointerdown',onPointerDown);renderer.domElement.removeEventListener('click',onCanvasClick);document.removeEventListener('visibilitychange',onVisibility);window.removeEventListener('resize',onResize);controls.removeEventListener('change',onControlChange);controls.dispose();scene.traverse(object=>{object.geometry?.dispose?.();if(Array.isArray(object.material))object.material.forEach(material=>material.dispose());else object.material?.dispose?.()});renderer.dispose();renderer.domElement.remove()}};
}
