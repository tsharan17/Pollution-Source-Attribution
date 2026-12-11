import { acceptTelemetry } from './store.js';

function createPacketAdapter(kind, subscribeExternal) {
  const receive = payload => {
    let packet = payload;
    if (typeof payload === 'string') {
      try { packet = JSON.parse(payload); }
      catch { return { accepted: false, errors: ['Incoming payload is not valid JSON.'] }; }
    }
    return acceptTelemetry(packet, kind);
  };
  return {
    kind,
    receive,
    bind(externalTransport) {
      if (!subscribeExternal || typeof externalTransport?.subscribe !== 'function') throw new TypeError(`${kind} adapter requires an externally configured subscribe(callback) transport.`);
      return externalTransport.subscribe(receive);
    }
  };
}

// These adapters consume already-configured transports. They open no ports, sockets or endpoints.
export const createHttpTelemetryAdapter = () => createPacketAdapter('HTTP backend adapter', true);
export const createWebSocketTelemetryAdapter = () => createPacketAdapter('WebSocket backend adapter', true);
export const createSerialGatewayTelemetryAdapter = () => createPacketAdapter('Serial-to-local-gateway adapter', true);
