import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location("run", Path(__file__).resolve().parent.parent / "run.py")
run = importlib.util.module_from_spec(spec)
spec.loader.exec_module(run)


def test_candidate_sockets_env_wins(tmp_path):
    (tmp_path / "api-123.sock").touch()
    assert run.candidate_sockets({"KICAD_API_SOCKET": "ipc:///x.sock"}, tmp_path) == ["ipc:///x.sock"]


def test_candidate_sockets_default_then_per_process(tmp_path):
    for name in ("api.sock", "api-200.sock", "api-100.sock", "api.lock"):
        (tmp_path / name).touch()
    assert run.candidate_sockets({}, tmp_path) == [
        f"ipc://{tmp_path}/api.sock",
        f"ipc://{tmp_path}/api-100.sock",
        f"ipc://{tmp_path}/api-200.sock",
    ]


def test_plugin_id_matches_plugin_json():
    import json

    meta = json.loads((Path(__file__).resolve().parent.parent / "plugin.json").read_text())
    assert meta["identifier"] == run.PLUGIN_ID
