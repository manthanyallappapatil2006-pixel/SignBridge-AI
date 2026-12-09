"""Bounded integration checks. Requires the signed member4_raw_demo and Node 24."""
import asyncio
import json
from dataclasses import replace
import subprocess
from pathlib import Path
import socket
import sys
from urllib.request import urlopen

import psutil
import pytest
import uvicorn
import websockets

from backend import server
from ml.firmware_adapter import parse_firmware_line
from ml.predict import SignBridgePredictor
from ml.preprocess import CalibrationError, CalibrationProfile
from simulator.sensor_stream import make_sensor_packet


def test_transport_and_genuine_guard():
    # Exercise the genuine guard before classifier state is needed.
    guard = object.__new__(SignBridgePredictor)
    guard.data_source = "genuine_isl_glove"
    guard._explicit_protocol = True
    guard.protocol_mode = "firmware_v1_raw"
    for i in range(50):
        parsed = parse_firmware_line(json.dumps(make_sensor_packet(i*20, i)),
                                     protocol_mode=guard.protocol_mode)
        assert parsed.kind == "sensor" and parsed.packet.simulated
        with pytest.raises(CalibrationError, match="Simulated packet"):
            guard.push_packet(parsed.packet)


def test_genuine_configuration(tmp_path, monkeypatch):
    values = dict(PORT="COM95", PARTICIPANT="P01", SESSION="LIVE", GLOVE="G01",
                  ADC_ATTENUATION="ADC_11db", CALIBRATION=str(tmp_path/"absent.json"), BAUD="115200")
    for key, value in values.items():
        monkeypatch.setenv("SIGNBRIDGE_"+key, value)
    monkeypatch.setenv("SIGNBRIDGE_TRACK", "genuine")
    monkeypatch.setenv("SIGNBRIDGE_MODEL_VERSION", "unavailable")
    async def check():
        async with server.lifespan(server.app):
            health = await server.health()
            assert health.status_code == 503
            state = json.loads(health.body)["ml_stream"]
            assert "Missing calibration" in state["last_error"] and state["pid"] is None
    asyncio.run(check())
    Path(values["CALIBRATION"]).touch()
    command = server.predictor_command("genuine", "unavailable")
    assert command[command.index("--source")+1] == "serial"
    for flag in ("port","participant","session","glove","adc-attenuation","calibration","baud"):
        assert command[command.index("--"+flag)+1] == values[flag.upper().replace("-","_")]

    # Negative fixtures only; no records are added to the genuine registry.
    profile = replace(CalibrationProfile.identity("raw_adc"), participant_id="P01", session_id="LIVE",
                      glove_id="G01", adc_attenuation="ADC_11db", protocol_mode="firmware_v1_raw",
                      data_source="simulated")
    profile.save(Path(values["CALIBRATION"]))
    failed = subprocess.run(command, capture_output=True, text=True, timeout=30)
    assert failed.returncode and "Unknown genuine version" in failed.stderr and not failed.stdout
    mismatch = command.copy()
    mismatch[mismatch.index("--participant")+1] = "wrong"
    failed = subprocess.run(mismatch, capture_output=True, text=True, timeout=30)
    assert failed.returncode and "Supply matching" in failed.stderr and not failed.stdout


def test_bounded_restarts():
    async def check():
        state = {}
        await asyncio.wait_for(server.supervise([sys.executable, "-c",
            "import sys;sys.stderr.write('missing test dependency');sys.exit(1)"], state, {}), 15)
        assert state["restarts"] == 3 and state["pid"] is None and state["state"] == "error"
        assert state["last_error"] == "missing test dependency"
    asyncio.run(check())


def test_slow_sender():
    class FakeSocket:
        def __init__(self, slow):
            self.slow = slow
            self.sent = asyncio.Queue()
        async def accept(self): pass
        async def close(self): pass
        async def receive_text(self): await asyncio.Event().wait()
        async def send_json(self, value):
            if self.slow: await asyncio.Event().wait()
            await self.sent.put(value)

    async def check():
        fast, slow = FakeSocket(False), FakeSocket(True)
        server.app.state.clients = {}
        tasks = [asyncio.create_task(server.websocket_endpoint(ws)) for ws in (fast, slow)]
        try:
            await asyncio.sleep(0.01)
            for i in range(4):
                for queue in server.app.state.clients: queue.put_nowait(i)
                assert await asyncio.wait_for(fast.sent.get(), 0.25) == i
            await asyncio.wait_for(tasks[1], 3)
            assert len(server.app.state.clients) == 1
        finally:
            for task in tasks: task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
    asyncio.run(check())


def test_live_pipeline(monkeypatch):
    monkeypatch.setenv("SIGNBRIDGE_TRACK", "simulated")
    monkeypatch.setenv("SIGNBRIDGE_MODEL_VERSION", "member4_raw_demo")
    def read_health(port):
        with urlopen(f"http://127.0.0.1:{port}/health", timeout=2) as response:
            return json.load(response)
    async def check():
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
            runner = uvicorn.Server(uvicorn.Config(server.app, log_level="warning"))
            serving = asyncio.create_task(runner.serve(sockets=[sock]))
            children = []
            try:
                async with asyncio.timeout(120):
                    while not runner.started:
                        if serving.done(): serving.result()
                        await asyncio.sleep(.05)
                    url = f"ws://127.0.0.1:{port}/ws"
                    async with websockets.connect(url) as first, websockets.connect(url) as second:
                        events = []
                        for _ in range(2):
                            a,b = await asyncio.gather(first.recv(), second.recv())
                            assert a == b
                            events.append(json.loads(a))
                        a,b = events
                        assert server.valid_event(a) and server.valid_event(b)
                        assert a["text"] == b["text"] and a["event_id"] < b["event_id"]
                        assert b["data_source"] == "simulated" and b["model_version"] == "member4_raw_demo"
                        for bad in (dict(b, gesture="OTHER"), dict(b, gesture="IDLE"),
                                    dict(b, confidence=True), dict(b, latency_ms={}), dict(b, text=" ")):
                            assert not server.valid_event(bad)
                        state = await asyncio.to_thread(read_health, port)
                        assert state["connected_mobile_clients"] == 2
                        children.append(psutil.Process(state["ml_stream"]["pid"]))
                        original = children[0]
                        children.extend(original.children(recursive=True))
                        original.kill()
                        c = json.loads(await first.recv())
                        assert c["event_id"] > b["event_id"]
                    async with websockets.connect(url) as again:
                        d = json.loads(await again.recv())
                        assert d["event_id"] > c["event_id"]
                    state = await asyncio.to_thread(read_health, port)
                    assert state["ml_stream"]["restarts"] == 1
                    children.append(psutil.Process(state["ml_stream"]["pid"]))
                    children.extend(children[-1].children(recursive=True))
                    assert not children[0].is_running()
                    # Connect the production mobile WebSocket client to the live relay.
                    node = await asyncio.create_subprocess_exec("node", "mobile-app/test-events.mjs",
                            f"127.0.0.1:{port}")
                    try:
                        await asyncio.wait_for(node.wait(), 32)
                    finally:
                        if node.returncode is None:
                            node.kill()
                            await node.wait()
                    assert node.returncode == 0
            finally:
                runner.should_exit = True
                await asyncio.wait_for(serving, 10)
            assert all(not p.is_running() for p in children)
    asyncio.run(check())
