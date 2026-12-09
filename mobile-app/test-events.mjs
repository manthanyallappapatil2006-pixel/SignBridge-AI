import assert from 'node:assert/strict';
import {createHandler, addHistory} from './src/events.ts';

let input = '';
if (process.argv[2]) {
  const {connectToBackend} = await import('./src/websocket.ts');
  const live = [];
  let link;
  try {
    await new Promise((resolve, reject) => {
      const timeout = setTimeout(() => reject(new Error('Live mobile receive timeout')), 25000);
      link = connectToBackend(process.argv[2], event => {
        live.push(event);
        if (live.length === 2) { clearTimeout(timeout); resolve(); }
      }, () => {});
    });
  } finally { link?.close(); }
  input = JSON.stringify(live);
} else {
  for await (const chunk of process.stdin) input += chunk;
}
const [a,b] = JSON.parse(input);
assert.ok(a.event_id < b.event_id && a.text === b.text && a.data_source === 'simulated');
const calls = [], notices = [];
let stops = 0, history = [];
const voice = {speak: (text, options) => calls.push({text,options}), stop: async () => { stops++; }};
const handler = createHandler(voice, msg => notices.push(msg));
const display = event => { history = addHistory(history, event); };
for (const bad of [null, {...a, gesture:'IDLE'}, {...a, gesture:'OTHER'}, {...a, confidence:'1'},
                   {...a, latency_ms:{}}, {...a, data_source:'unknown'}]) handler.accept(bad, display);
assert.equal(history.length, 0);
for (const ev of [a,a,b,b]) handler.accept(ev, display);
assert.deepEqual(history, [b,a]);
assert.equal(calls.length, 1);
calls[0].options.onDone();
assert.deepEqual(calls.map(c => c.text), [a.text,b.text]);
assert.equal(calls[1].options.language, 'en-IN');
assert.equal(stops, 0);
handler.speak(b);
calls[1].options.onDone();
assert.equal(calls.length, 3);
for (let i=1; i<=25; i++) handler.accept({...b,event_id:b.event_id+i}, display);
assert.equal(history.length,20);
assert.equal(notices.length,17);
await handler.stop();
calls[2].options.onDone();
assert.equal(calls.length,3);
assert.equal(stops,1);
console.log('Production handler processed real WebSocket frames, queue, replay, stop and history assertions passed.');

// Run the production reconnect/teardown code with a controllable transport.
const {connectToBackend, endpoint} = await import('./src/websocket.ts');
assert.equal(endpoint('laptop:9040'), 'ws://laptop:9040/ws');
assert.equal(endpoint('10.0.0.2'), 'ws://10.0.0.2:8000/ws');
assert.equal(endpoint('localhost:70000'), null);
const sockets = [], statuses = [], received = [];
class Socket {
  constructor(url) { this.url = url; sockets.push(this); }
  close() { this.onclose?.(); }
}
globalThis.WebSocket = Socket;
const link = connectToBackend('localhost:9040', e => received.push(e), s => statuses.push(s));
sockets[0].onopen();
sockets[0].onmessage({data:'broken'});
sockets[0].onmessage({data:'{}'});
assert.deepEqual(received, []);
assert.equal(statuses.at(-1), 'Invalid message received');
sockets[0].onerror();
assert.match(statuses.at(-1), /retrying/);
await new Promise(resolve => setTimeout(resolve, 2150));
assert.equal(sockets.length, 2);
sockets[0].onmessage({data:JSON.stringify(a)});
sockets[1].onmessage({data:JSON.stringify(b)});
assert.deepEqual(received, [b]);
link.close();
sockets[1].onmessage({data:JSON.stringify(a)});
await new Promise(resolve => setTimeout(resolve, 2150));
assert.equal(sockets.length, 2);
assert.deepEqual(received, [b]);
