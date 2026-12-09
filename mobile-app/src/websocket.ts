import { validEvent, type GestureEvent } from './events.ts';

export function endpoint(address: string) {
  if (!/^[a-z\d](?:[a-z\d.-]*[a-z\d])?(?::\d{1,5})?$/i.test(address)) return null;
  const [host, port = '8000'] = address.split(':');
  if (+port < 1 || +port > 65535) return null;
  return `ws://${host}:${port}/ws`;
}

export function connectToBackend(address: string, onEvent: (event: GestureEvent) => void,
                                 onStatus: (status: string) => void) {
  let socket: WebSocket | null = null;
  let timer: ReturnType<typeof setTimeout> | undefined;
  let closed = false;
  const url = endpoint(address);
  const connect = () => {
    if (closed) return;
    if (!url) { onStatus('Enter laptop IP or hostname with optional port'); return; }
    onStatus('Connecting...');
    let current: WebSocket;
    try { current = new WebSocket(url); }
    catch { onStatus('Connection failed - retrying'); timer = setTimeout(connect, 2000); return; }
    socket = current;
    const live = () => !closed && socket === current;
    current.onopen = () => { if (live()) onStatus('Connected'); };
    current.onmessage = message => {
      if (!live()) return;
      try {
        const value = JSON.parse(message.data);
        if (validEvent(value)) { onEvent(value); return; }
      } catch { /* malformed frame */ }
      onStatus('Invalid message received');
    };
    current.onerror = () => { if (live()) current.close(); };
    current.onclose = () => {
      if (!live()) return;
      socket = null;
      onStatus('Disconnected - retrying...');
      timer = setTimeout(connect, 2000);
    };
  };
  connect();
  return { close() { closed = true; clearTimeout(timer); socket?.close(); } };
}
