export type GestureEvent = {
  session_id: string; event_id: number; gesture: string; confidence: number;
  text: string; language: 'en-IN'; timestamp_ms: number;
  data_source: 'simulated' | 'genuine_isl_glove'; model_version: string;
  latency_ms: Record<string, number>;
};

function record(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function positiveNumber(value: unknown) {
  return typeof value === 'number' && Number.isFinite(value) && value >= 0;
}

export function validEvent(value: unknown): value is GestureEvent {
  if (!record(value) || Object.keys(value).length !== 10 || !record(value.latency_ms)) return false;
  const latency = value.latency_ms;
  return ['session_id', 'gesture', 'text', 'model_version'].every(k =>
    typeof value[k] === 'string' && value[k].trim().length > 0)
    && !['IDLE', 'OTHER'].includes(String(value.gesture).trim())
    && ['event_id', 'timestamp_ms'].every(k => positiveNumber(value[k]) && Number.isSafeInteger(value[k]))
    && value.language === 'en-IN' && (value.data_source === 'simulated' || value.data_source === 'genuine_isl_glove')
    && typeof value.confidence === 'number' && positiveNumber(value.confidence) && value.confidence <= 1
    && ['feature_ms','model_ms','recognition_lag_ms'].every(k => positiveNumber(latency[k]))
    && Object.values(latency).every(positiveNumber);
}

type Voice = {
  speak: (text: string, options: {language: string; rate: number;
    onDone: () => void; onStopped: () => void; onError: () => void}) => void;
  stop: () => Promise<void>;
};

export function createHandler(voice: Voice, warn: (msg: string) => void) {
  let lastId = -1;
  let pending: GestureEvent[] = [];
  let active: symbol | null = null;
  let stopping: Promise<void> | null = null;
  function next() {
    if (active || stopping) return;
    const event = pending.shift();
    if (!event) return;
    const token = active = Symbol();
    const done = () => {
      if (active === token) { active = null; next(); }
    };
    const failed = () => { warn('Speech engine error'); done(); };
    try {
      voice.speak(event.text, {language: event.language, rate: 0.95,
        onDone: done, onStopped: done, onError: failed});
    } catch { failed(); }
  }
  function speak(event: GestureEvent) {
    if (pending.length >= 8) { warn('Speech queue full. Use Speak Again.'); return; }
    pending.push(event);
    next();
  }
  return {
    accept(value: unknown, display: (event: GestureEvent) => void) {
      if (!validEvent(value) || value.event_id <= lastId) return;
      lastId = value.event_id;
      display(value);
      speak(value);
    },
    speak,
    stop() {
      pending = [];
      active = null;
      if (!stopping) stopping = voice.stop().catch(() => warn('Speech stop failed')).finally(() => {
        stopping = null;
        next();
      });
      return stopping;
    },
  };
}

export function addHistory(previous: GestureEvent[], event: GestureEvent) {
  return [event, ...previous.slice(0, 19)];
}
