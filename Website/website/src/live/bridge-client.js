// Connects the Live store to polso_bridge.py (board serial port -> browser) when that bridge is serving this page.
// With the plain preview server there is no /api/bridge, so nothing happens and the page stays "NOT CONNECTED".
import { createSerialGatewayTelemetryAdapter } from './adapters.js';
import { setPositionRequired, setBridgeStatus } from './store.js';

function pill() {
  const el = document.createElement('div');
  el.id = 'polso-bridge-pill';
  el.setAttribute('role', 'status');
  el.style.cssText = 'position:fixed;left:14px;bottom:14px;z-index:9999;max-width:min(205px,calc(100vw - 28px));padding:7px 12px;border-radius:10px;font:500 12px/1.3 var(--font-sans,system-ui,sans-serif);letter-spacing:.02em;background:rgba(20,24,32,.92);color:#cfe;border:1px solid rgba(120,200,180,.45);pointer-events:none;white-space:normal;overflow:hidden';
  document.body.append(el);
  return el;
}

export async function connectBridge() {
  let info = null;
  try {
    const r = await fetch('/api/bridge', { cache: 'no-store' });
    if (r.ok && (r.headers.get('content-type') || '').includes('json')) info = await r.json();
  } catch { /* no bridge: normal preview server */ }
  if (!info || info.bridge !== 'polso_bridge') return null;

  setPositionRequired(!info.positionOptional);
  const adapter = createSerialGatewayTelemetryAdapter();
  const el = pill();
  const show = (text, bad = false) => {
    el.textContent = `BOARD BRIDGE · ${text}`;
    el.style.borderColor = bad ? 'rgba(255,170,90,.7)' : 'rgba(120,200,180,.45)';
    el.style.color = bad ? '#ffd9b0' : '#cfe';
  };
  show(info.replay ? 'REPLAY of a recorded session (not live)' : `connecting to ${info.port}…`);

  const source = new EventSource('/api/stream');
  adapter.bind({
    subscribe(callback) {
      source.addEventListener('packet', ev => callback(ev.data));
      return () => source.close();
    }
  });
  source.addEventListener('status', ev => {
    try {
      const s = JSON.parse(ev.data);
      show(s.text, s.state === 'error' || s.state === 'no-data' || s.state === 'fault');
      setBridgeStatus({ ...s, replay: Boolean(info.replay), port: info.port, speed: info.speed || 1 });
    } catch { /* ignore malformed status */ }
  });
  source.onerror = () => { show('bridge not reachable — is polso_bridge running?', true); setBridgeStatus({ state: 'unreachable', text: 'The bridge program is not reachable. Is its window still open?', replay: Boolean(info.replay), port: info.port }); };
  window.polsoBridge = { info, source };
  return info;
}
