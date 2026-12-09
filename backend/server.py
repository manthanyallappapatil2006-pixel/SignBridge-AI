
import asyncio
import json
import sys
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, WebSocket, WebSocketDisconnect

from .inference import get_prediction
from .sensor_schema import SensorWindow


PROJECT_ROOT = Path(__file__).resolve().parents[1]

MODEL_VERSION = "member4_raw_demo"
DATA_SOURCE = "simulated"

connected_clients: set[WebSocket] = set()

ml_status = {
    "connected": False,
    "data_source": DATA_SOURCE,
    "model_version": MODEL_VERSION,
    "last_event_id": None,
    "last_error": None,
}

predictor_process = None


def valid_event(event: dict) -> bool:
    required = (
        "session_id",
        "event_id",
        "gesture",
        "confidence",
        "text",
        "language",
        "timestamp_ms",
        "data_source",
        "model_version",
        "latency_ms",
    )

    if not all(key in event for key in required):
        return False

    if event["gesture"] in ("IDLE", "OTHER"):
        return False

    return True


async def broadcast_event(event: dict):
    disconnected = set()

    for client in connected_clients.copy():
        try:
            await client.send_json(event)
        except Exception:
            disconnected.add(client)

    connected_clients.difference_update(disconnected)


async def read_predictor_output(process):
    while True:
        line = await process.stdout.readline()

        if not line:
            break

        try:
            event = json.loads(line.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            print("Ignored invalid ML output line")
            continue

        if not isinstance(event, dict) or not valid_event(event):
            continue

        ml_status["last_event_id"] = event["event_id"]
        ml_status["data_source"] = event["data_source"]
        ml_status["model_version"] = event["model_version"]

        await broadcast_event(event)

    return_code = await process.wait()

    ml_status["connected"] = False

    if return_code != 0:
        ml_status["last_error"] = (
            f"ML predictor exited with code {return_code}"
        )


@asynccontextmanager
async def lifespan(app: FastAPI):
    global predictor_process

    command = [
        sys.executable,
        "-m",
        "ml.predict",
        "--track",
        "simulated",
        "--model-version",
        MODEL_VERSION,
        "--source",
        "sim",
        "--protocol",
        "firmware_v1_raw",
    ]

    try:
        predictor_process = await asyncio.create_subprocess_exec(
            *command,
            cwd=str(PROJECT_ROOT),
            stdout=asyncio.subprocess.PIPE,
            stderr=None,
        )

        ml_status["connected"] = True
        ml_status["last_error"] = None

        reader_task = asyncio.create_task(
            read_predictor_output(predictor_process)
        )

    except Exception as exc:
        ml_status["connected"] = False
        ml_status["last_error"] = str(exc)
        reader_task = None

    yield

    if predictor_process and predictor_process.returncode is None:
        predictor_process.terminate()

        try:
            await asyncio.wait_for(predictor_process.wait(), timeout=5)
        except asyncio.TimeoutError:
            predictor_process.kill()
            await predictor_process.wait()

    if reader_task:
        await reader_task


app = FastAPI(
    title="SignBridge AI Backend",
    description="Backend for the ISL gesture-to-text-and-speech prototype",
    version="0.1.0",
    lifespan=lifespan,
)


@app.get("/")
def home():
    return {
        "project": "SignBridge AI",
        "status": "running",
        "module": "Backend",
    }


@app.get("/health")
def health():
    return {
        "status": "healthy",
        "ml_stream": ml_status,
        "connected_mobile_clients": len(connected_clients),
    }


@app.post("/sensor")
def receive_sensor_data(sensor_window: SensorWindow):
    data = sensor_window.model_dump()
    prediction = get_prediction(data)

    return {
        "status": "received",
        "packets_received": len(data["packets"]),
        "prediction": prediction,
    }


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    await websocket.accept()
    connected_clients.add(websocket)

    try:
        while True:
            await websocket.receive_text()

    except WebSocketDisconnect:
        print("Mobile app disconnected")

    finally:
        connected_clients.discard(websocket)
