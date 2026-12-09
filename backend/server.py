"""Single-worker local PredictionEvent relay. Launch with python -m backend.server."""
import asyncio
from contextlib import asynccontextmanager, suppress
import json
import math
import os
from pathlib import Path
import sys

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse

ROOT = Path(__file__).resolve().parents[1]
SAFE_INT = 2**53 - 1


def setting(name, default=None):
    value = os.getenv("SIGNBRIDGE_" + name, default)
    if not value or not value.strip():
        raise ValueError(f"Set SIGNBRIDGE_{name}")
    return value.strip()


def predictor_command(track, version):
    if track not in ("simulated", "genuine"):
        raise ValueError("SIGNBRIDGE_TRACK must be genuine or simulated")
    command = [sys.executable, "-u", "-m", "ml.predict", "--track", track,
               "--source", "serial" if track == "genuine" else "sim",
               "--model-version", version, "--protocol", setting("PROTOCOL", "firmware_v1_raw")]
    if track == "genuine":
        for flag in ("port", "participant", "session", "glove", "adc-attenuation", "calibration"):
            command.extend(["--" + flag, setting(flag.upper().replace("-", "_"))])
        if not (ROOT / command[-1]).is_file():
            raise ValueError(f"Missing calibration file: {command[-1]}")
        command.extend(["--baud", setting("BAUD", "115200")])
    return command


def valid_event(e):
    if not isinstance(e, dict):
        return False
    if set(e) != {"session_id", "event_id", "gesture", "confidence", "text", "language",
                  "timestamp_ms", "data_source", "model_version", "latency_ms"}:
        return False
    strings = ("session_id", "model_version", "gesture", "text")
    if any(not isinstance(e.get(k), str) or not e[k].strip() for k in strings):
        return False
    if any(type(e.get(k)) is not int or not 0 <= e[k] <= SAFE_INT for k in ("timestamp_ms", "event_id")):
        return False
    def number(v):
        return type(v) in (float, int) and 0 <= v <= sys.float_info.max and math.isfinite(v)
    latency = e.get("latency_ms")
    return (e["gesture"].strip() not in ("IDLE", "OTHER") and e.get("language") == "en-IN"
            and e.get("data_source") in ("simulated", "genuine_isl_glove")
            and number(e.get("confidence")) and e["confidence"] <= 1
            and isinstance(latency, dict)
            and all(number(latency.get(k)) for k in ("feature_ms", "model_ms", "recognition_lag_ms"))
            and all(number(v) for v in latency.values()))


async def stderr_status(pipe, status):
    async for raw in pipe:
        line = raw.decode(errors="replace").strip()
        if line.startswith("[serial] disconnected:"):
            status.update(state="disconnected", last_error=line)
        elif line.startswith("[SignBridgePredictor]"):
            status["loaded_version"] = line.split("model=", 1)[1].split(" |", 1)[0]
            if status["track"] == "simulated":
                status.update(state="waiting", last_error=None)
        elif line.startswith("[serial] connected:"):
            status.update(state="waiting", last_error=None)
        elif line:
            status["last_error"] = line[-800:]


async def supervise(command, status, clients):
    # Windows venv python.exe is a redirector. Own the interpreter directly
    # while giving CPython the same environment selection as that redirector.
    child_env = os.environ.copy()
    if sys.platform == "win32" and sys.prefix != sys.base_prefix and command[0] == sys.executable:
        child_env["__PYVENV_LAUNCHER__"] = sys.executable
        command = [sys._base_executable, *command[1:]]
    for attempt in range(4):
        status.update(state="starting", restarts=attempt, pid=None, last_error=None)
        process = None
        reader = None
        try:
            process = await asyncio.create_subprocess_exec(*command, cwd=ROOT, env=child_env,
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
            status["pid"] = process.pid
            reader = asyncio.create_task(stderr_status(process.stderr, status))
            async for raw in process.stdout:
                try:
                    event = json.loads(raw)
                except (ValueError, UnicodeError):
                    continue
                if not valid_event(event) or event["data_source"] != status["data_source"]:
                    continue
                if status["model_version"] not in ("latest", event["model_version"]):
                    continue
                status.update(state="streaming", last_event_id=event["event_id"],
                              loaded_version=event["model_version"], last_error=None)
                for queue, overflow in clients.items():
                    if queue.full():
                        overflow.set()
                    else:
                        queue.put_nowait(event)
            code = await process.wait()
            await reader
            status["last_error"] = status["last_error"] or f"Predictor exited ({code})"
        except (OSError, ValueError) as exc:
            status["last_error"] = str(exc)
        finally:
            if process and process.returncode is None:
                with suppress(ProcessLookupError):
                    process.terminate()
                try:
                    await asyncio.wait_for(process.wait(), 3)
                except TimeoutError:
                    process.kill()
                    await process.wait()
            if reader:
                await reader
            status.update(pid=None, loaded_version=None)
        status["state"] = "error" if attempt == 3 else "disconnected"
        if attempt < 3:
            await asyncio.sleep(2**attempt)


@asynccontextmanager
async def lifespan(app):
    track = os.getenv("SIGNBRIDGE_TRACK", "simulated")
    status = app.state.stream = dict(state="starting", track=track, data_source={
        "simulated": "simulated", "genuine": "genuine_isl_glove"}.get(track),
        model_version=None, loaded_version=None, pid=None, last_event_id=None, restarts=0, last_error=None)
    clients = app.state.clients = {}
    task = None
    try:
        version = setting("MODEL_VERSION", "member4_raw_demo" if track == "simulated" else None)
        status["model_version"] = version
        task = asyncio.create_task(supervise(predictor_command(track, version), status, clients))
    except ValueError as exc:
        status.update(state="error", last_error=str(exc))
    try:
        yield
    finally:
        if task:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task


app = FastAPI(title="SignBridge AI Backend", lifespan=lifespan)


@app.get("/")
def home():
    return {"project": "SignBridge AI", "module": "Backend"}


@app.get("/health")
async def health():
    stream = app.state.stream
    ready = stream["state"] in ("waiting", "streaming")
    return JSONResponse({"status": "healthy" if ready else stream["state"],
                         "ml_stream": dict(stream, connected=ready),
                         "connected_mobile_clients": len(app.state.clients)}, status_code=200 if ready else 503)


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    await websocket.accept()
    queue = asyncio.Queue(maxsize=16)
    overflow = asyncio.Event()
    app.state.clients[queue] = overflow

    async def send():
        while True:
            event = await queue.get()
            await asyncio.wait_for(websocket.send_json(event), 2)

    async def receive():
        while True:
            await websocket.receive_text()

    tasks = [asyncio.create_task(coro) for coro in (send(), receive(), overflow.wait())]
    try:
        done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for task in done:
            task.result()
    except (WebSocketDisconnect, OSError, TimeoutError):
        pass
    finally:
        app.state.clients.pop(queue, None)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        with suppress(WebSocketDisconnect, RuntimeError, OSError, TimeoutError):
            await asyncio.wait_for(websocket.close(), 1)


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host=setting("HOST", "127.0.0.1"), port=int(setting("BACKEND_PORT", "8000")),
                loop="asyncio")
