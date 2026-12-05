
from fastapi import FastAPI, WebSocket, WebSocketDisconnect

app = FastAPI(
    title="SignBridge AI Backend",
    description="Backend for the ISL gesture-to-text-and-speech prototype",
    version="0.1.0"
)


@app.get("/")
def home():
    return {
        "project": "SignBridge AI",
        "status": "running",
        "module": "Backend"
    }


@app.get("/health")
def health():
    return {"status": "healthy"}


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    await websocket.accept()

    # MOCK EVENT ONLY — not a real ML prediction.
    mock_event = {
        "event_id": 101,
        "gesture": "WATER",
        "confidence": 0.94,
        "text": "Water",
        "language": "en-IN",
        "is_mock": True
    }

    try:
        await websocket.send_json(mock_event)

        while True:
            await websocket.receive_text()
        
    except WebSocketDisconnect:
        print("Mobile app disconnected")
