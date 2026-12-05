
export type GestureEvent = {
    event_id: number;
    gesture: string;
    confidence: number;
    text: string;
    language: string;
    is_mock?: boolean;
};

export function connectToBackend(
    serverIp: string,
    onEvent: (event: GestureEvent) => void,
    onStatus: (status: string) => void
) {
    const socket = new WebSocket(`ws://${serverIp}:8000/ws`);

    onStatus('Connecting...');

    socket.onopen = () => {
        console.log('SignBridge: WebSocket connected');
        onStatus('Connected');
    };
    socket.onmessage = (message) => {
        try {
            const event: GestureEvent = JSON.parse(message.data);
            onEvent(event);
        } catch {
            onStatus('Invalid message received');
        }
    };

    socket.onerror = () => {
        onStatus('Connection error');
    };

    socket.onclose = (event) => {
        console.log('SignBridge: WebSocket closed', event.code, event.reason);
        onStatus('Disconnected');
    };

    return socket;
}
