import {mountIsometricCity} from '../../animations/isometric-city.js';

export const hardwareSvg=`<svg class="hardware-art float" viewBox="0 0 260 230" role="img" aria-label="Planned PMS7003, BME688 and STM32 NUCLEO-G474RE sensor package">
<defs><linearGradient id="board" x1="0" x2="1"><stop offset="0" stop-color="#14684a"/><stop offset="1" stop-color="#0c3d33"/></linearGradient><radialGradient id="nodeGlow"><stop stop-color="#eafff6"/><stop offset="1" stop-color="#2dff9a" stop-opacity="0"/></radialGradient></defs>
<ellipse cx="120" cy="170" rx="110" ry="34" fill="none" stroke="#2dff9a" stroke-opacity=".5" stroke-width="2"/><ellipse cx="120" cy="170" rx="80" ry="22" fill="none" stroke="#5ad8ff" stroke-opacity=".5"/>
<path d="M20 140 150 110 225 150 95 188Z" fill="url(#board)" stroke="#2dff9a" stroke-opacity=".7"/>
<path d="m60 128 60-14 30 14-60 14Zm0 0V98l60-14v30m0 0V84l30 14v30" fill="#9aa7ab" stroke="#d6dfe1" stroke-width=".8"/><path d="m60 98 60-14 30 14-60 14Z" fill="#c4cdd0"/>
<path d="m132 148 36-9 24 12-36 9Zm0 0v-22l36-9v22m0 0v-22l24 12v22" fill="#cfd8da" stroke="#fff" stroke-width=".6"/>
<rect x="42" y="152" width="22" height="14" fill="#e8eef0" transform="skewY(-12)"/><rect x="80" y="170" width="52" height="7" fill="#0a2e27" transform="skewY(-14)"/>
<path d="m205 150 21-128" stroke="#101b1d" stroke-width="9" stroke-linecap="round"/><g fill="none" stroke="#5ad8ff" stroke-width="3" stroke-linecap="round"><path d="M92 54a28 28 0 0 1 56 0"/><path d="M104 62a16 16 0 0 1 32 0"/></g><circle cx="120" cy="72" r="4" fill="#5ad8ff" class="v7-pulse"/>
<circle r="2.6" fill="#8ff"><animateMotion dur="2.6s" repeatCount="indefinite" path="M110 120 Q170 50 205 70"/></circle><circle r="2.2" fill="#2dff9a"><animateMotion dur="2.6s" begin="1.3s" repeatCount="indefinite" path="M110 120 Q170 50 205 70"/></circle>
<g fill="#bfffee" font-family="JetBrains Mono,monospace" font-size="6"><text x="23" y="205">STM32 NUCLEO-G474RE</text><text x="165" y="191">PMS7003 · BME688</text></g><circle cx="205" cy="70" r="12" fill="url(#nodeGlow)"/></svg>`;

function twinSvg(){
 let seed=11;const rand=()=>((seed=seed*16807%2147483647)/2147483647);
 const P=(x,y)=>[130+(x-y)*17,40+(x+y)*8.5];
 const poly=(points,fill,stroke='')=>`<path d="M${points.map(p=>p.map(q=>Number(q).toFixed(1)).join(' ')).join('L')}Z" fill="${fill}"${stroke?` stroke="${stroke}" stroke-width=".7"`:''}/>`;
 let art='<defs><radialGradient id="heat"><stop offset="0" stop-color="#ff2a2a"/><stop offset=".35" stop-color="#ffd93a"/><stop offset=".7" stop-color="#2dff9a" stop-opacity=".7"/><stop offset="1" stop-color="#2dff9a" stop-opacity="0"/></radialGradient><linearGradient id="cityGlass" x1="0" x2="1"><stop stop-color="#3548b0"/><stop offset="1" stop-color="#718cff"/></linearGradient></defs>';
 const n=7;art+=poly([P(-.4,-.4),P(n+.4,-.4),P(n+.4,n+.4),P(-.4,n+.4)],'#1a1058','#c46bff');art+='<ellipse cx="150" cy="105" rx="68" ry="22" fill="url(#heat)" class="v7-heat" opacity=".92"/>';
 for(let i=0;i<n;i++)for(let j=0;j<n;j++){
   if(rand()<.18)continue;const h=8+rand()*rand()*60,w=.72,a=i+.14,b=j+.14,V=(x,y,z)=>{const q=P(x,y);return[q[0],q[1]-z]};
   art+=poly([V(a+w,b,0),V(a+w,b+w,0),V(a+w,b+w,h),V(a+w,b,h)],'#2b3fb8')+poly([V(a,b+w,0),V(a+w,b+w,0),V(a+w,b+w,h),V(a,b+w,h)],'#1f2d8c')+poly([V(a,b,h),V(a+w,b,h),V(a+w,b+w,h),V(a,b+w,h)],'url(#cityGlass)');
 }
 [[1.5,1.5],[3.5,5],[5.5,2.5],[4,3.5]].forEach(([x,y],k)=>{const q=P(x,y);art+=`<circle cx="${q[0]}" cy="${q[1]}" r="2.6" fill="#9ff"/><circle cx="${q[0]}" cy="${q[1]}" r="3" fill="none" stroke="#c9b3ff" class="v7-pulse" style="animation-delay:${k*.6}s"/>`});
 return art;
}

export function renderV7Home(){return `<main id="home" class="v7-home" aria-label="PolSo-19 Environmental Intelligence Platform">
<span class="haze h1" aria-hidden="true"></span><span class="haze h2" aria-hidden="true"></span><canvas id="v7-city" aria-hidden="true"></canvas>
<div class="v7-logo"><svg width="44" height="44" viewBox="0 0 40 40" aria-hidden="true"><path d="M6 34C4 18 14 6 34 5c1 20-9 31-24 30" fill="#2dff9a"/><path d="M8 33C15 22 22 15 31 9" stroke="#04302f" stroke-width="2" fill="none"/></svg><span><b>PolSo-19</b><small>Pollution Source Attribution</small></span></div>
<div class="id"><h1 aria-label="PolSo-19">${[...'PolSo-19'].map((c,i)=>`<span style="--i:${i}" aria-hidden="true">${c}</span>`).join('')}</h1><h2>AI-powered pollution source attribution<br>and environmental digital twin</h2><p>An intelligent environmental platform combining sensor fusion, AI-driven source identification and urban air-pollution simulation.</p></div>
<div class="two">
 <div class="pw l"><i class="glow"></i><button class="panel" data-choice="/live/dashboard" aria-label="Live monitoring"><span class="in"><span class="chip a">NOT CONNECTED</span>${hardwareSvg}<span class="t"><h3>Live<br>Monitoring</h3><p>Monitor and analyse environmental information through connected sensor hardware.</p></span></span><span class="go">Enter live environment <b class="ar">→</b></span></button></div>
 <div class="pw s"><i class="glow"></i><button class="panel" data-choice="/simulated/dashboard" aria-label="Simulated environment"><span class="in"><i class="scan"></i><span class="chip v">DIGITAL TWIN · SIMULATION PREVIEW</span><svg class="camera" viewBox="0 0 260 230" role="img" aria-label="Isometric digital twin with sensor nodes"><g class="twin-city">${twinSvg()}</g></svg><span class="t"><h3>Simulated<br>Environment</h3><p>Explore urban pollution scenarios through an interactive environmental digital twin.</p></span></span><span class="go">Enter simulated environment <b class="ar">→</b></span></button></div>
 <span class="link"><i></i></span><span class="link r"><i></i></span>
 <div class="fusion-core" role="img" aria-label="PolSo-19 Sensor Fusion Core: mobile sensor readings and the simulated environment converge through orbital data paths">
  <span class="fusion-aura"></span><span class="fusion-orbit orbit-a"><i></i></span><span class="fusion-orbit orbit-b"><i></i></span><span class="fusion-orbit orbit-c"><i></i></span>
  <svg class="fusion-streams" viewBox="0 0 220 150" aria-hidden="true"><defs><linearGradient id="fusionLive"><stop stop-color="#31ffbd"/><stop offset="1" stop-color="#7effe8" stop-opacity=".1"/></linearGradient><linearGradient id="fusionTwin"><stop stop-color="#b28cff"/><stop offset="1" stop-color="#6398ff" stop-opacity=".1"/></linearGradient></defs><path d="M4 26Q66 26 107 74"/><path d="M216 28Q154 28 113 74"/><path d="M4 126Q66 126 107 77"/><path d="M216 124Q154 124 113 77"/><circle cx="4" cy="26" r="3"/><circle cx="216" cy="28" r="3"/><circle cx="4" cy="126" r="3"/><circle cx="216" cy="124" r="3"/></svg>
  <span class="fusion-monogram"><svg viewBox="0 0 40 40" aria-hidden="true"><path d="M6 34C4 18 14 6 34 5c1 20-9 31-24 30" fill="#eafff6"/><path d="M8 33C15 22 22 15 31 9" stroke="#087c70" stroke-width="2" fill="none"/></svg></span>
  <span class="fusion-label">SENSOR FUSION<br><b>CORE</b></span><span class="fusion-readout readout-live">LIVE</span><span class="fusion-readout readout-twin">MODEL</span>
 </div>
</div>
<div class="strip" aria-label="Platform capabilities">
 <div><svg viewBox="0 0 30 30"><circle cx="15" cy="15" r="2"/><path d="M9 9a8 8 0 0 0 0 12M21 9a8 8 0 0 1 0 12M5 5a14 14 0 0 0 0 20M25 5a14 14 0 0 1 0 20"/></svg>Sensor Fusion</div>
 <div><svg viewBox="0 0 30 30"><rect x="8" y="8" width="14" height="14" rx="2"/><rect x="12" y="12" width="6" height="6"/><path d="M11 4v4M15 4v4M19 4v4M11 22v4M15 22v4M19 22v4M4 11h4M4 15h4M4 19h4M22 11h4M22 15h4M22 19h4"/></svg>Embedded Processing · STM32</div>
 <div><svg viewBox="0 0 30 30"><path d="M15 5c-4-2-9 1-8 5-3 2-2 7 1 8 0 4 5 6 7 3 2 3 7 1 7-3 3-1 4-6 1-8 1-4-4-7-8-5zM15 5v20"/></svg>AI-based Source Attribution</div>
 <div><svg viewBox="0 0 30 30"><path d="M15 5l10 5-10 5-10-5zM5 15l10 5 10-5M5 20l10 5 10-5"/></svg>Environmental Digital Twin</div>
 <div><svg viewBox="0 0 30 30"><path d="M6 25V16h5v9M13 25V9h5v16M20 25V5h5v20"/></svg>Urban Air Quality Analysis</div>
</div></main>`}

export function mountV7Home(){
 const city=document.querySelector('#v7-city');
 return mountIsometricCity(city);
}
