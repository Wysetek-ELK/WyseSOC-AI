import importlib.util
import subprocess
import sys
import time
from pathlib import Path

import pytest

COLLECTOR_PATH = (
    Path(__file__).resolve().parents[2]
    / "deployment"
    / "monitoring"
    / "server2"
    / "verdictum_gpu_collector.py"
)
spec = importlib.util.spec_from_file_location("verdictum_gpu_collector", str(COLLECTOR_PATH))
assert spec is not None and spec.loader is not None
gpu_mod = importlib.util.module_from_spec(spec)
sys.modules["verdictum_gpu_collector"] = gpu_mod
spec.loader.exec_module(gpu_mod)


def test_parse_valid_single_and_multi_gpu_csv():
    fields = [
        "index",
        "uuid",
        "name",
        "driver_version",
        "utilization.gpu",
        "memory.used",
        "memory.total",
        "memory.free",
        "temperature.gpu",
        "power.draw",
        "power.limit",
    ]
    csv_out = (
        "0, GPU-20a1f202-18bc-090c-db6a-1c13a9bbc7e7, Tesla T4, 580.178.04, 87, 13633, 15360, 1727, 51, 69.45, 70.00\n"
        "1, GPU-99999999-aaaa-bbbb-cccc-111111111111, Tesla T4, 580.178.04, 12, 1024, 15360, 14336, 40, 25.10, [Not Supported]\n"
    )
    samples = gpu_mod.parse_nvidia_smi_csv(csv_out, fields)
    assert len(samples) == 2

    s0 = samples[0]
    assert s0.index == "0"
    assert s0.uuid == "GPU-20a1f202-18bc-090c-db6a-1c13a9bbc7e7"
    assert s0.utilization_ratio == pytest.approx(0.87)
    assert s0.memory_used_bytes == 13633 * 1048576
    assert s0.memory_total_bytes == 15360 * 1048576
    assert s0.memory_free_bytes == 1727 * 1048576
    assert s0.temperature_celsius == pytest.approx(51.0)
    assert s0.power_watts == pytest.approx(69.45)
    assert s0.power_limit_watts == pytest.approx(70.0)

    # Unsupported optional field remains None, never 0
    s1 = samples[1]
    assert s1.power_limit_watts is None
    assert s1.utilization_ratio == pytest.approx(0.12)


def test_na_nan_inf_and_invalid_ranges_never_become_zero():
    fields = list(gpu_mod.REQUIRED_QUERY_FIELDS)
    csv_out = "0, GPU-abc, Tesla T4, 580.178.04, 150, NaN, 15360, [N/A], -999, Inf\n"
    samples = gpu_mod.parse_nvidia_smi_csv(csv_out, fields)
    s = samples[0]
    assert s.utilization_ratio is None  # > 100 rejected
    assert s.memory_used_bytes is None  # NaN rejected
    assert s.memory_total_bytes == 15360 * 1048576
    assert s.memory_free_bytes is None  # [N/A] rejected
    assert s.temperature_celsius is None  # out of range rejected
    assert s.power_watts is None  # Inf rejected

    prom = gpu_mod.format_prometheus_metrics(
        samples=samples,
        collection_success=True,
        last_success_timestamp=1700000000.0,
        collection_duration_seconds=0.05,
    )
    assert "verdictum_gpu_utilization_ratio" not in prom
    assert "verdictum_gpu_memory_used_bytes" not in prom
    assert "verdictum_gpu_power_watts" not in prom
    assert "verdictum_gpu_memory_total_bytes" in prom


def test_partial_or_malformed_csv_raises():
    with pytest.raises(ValueError):
        gpu_mod.parse_nvidia_smi_csv("0, GPU-abc, Tesla T4\n", list(gpu_mod.REQUIRED_QUERY_FIELDS))
    with pytest.raises(ValueError):
        gpu_mod.parse_nvidia_smi_csv("", list(gpu_mod.REQUIRED_QUERY_FIELDS))


def test_collector_subprocess_failure_timeout_and_recovery(tmp_path: Path, monkeypatch):
    out_path = tmp_path / "verdictum_gpu.prom"
    state_path = tmp_path / ".verdictum_gpu_last_success"

    monkeypatch.setattr(gpu_mod, "resolve_nvidia_smi_path", lambda p=None: "/usr/bin/nvidia-smi")
    monkeypatch.setattr(gpu_mod, "discover_supported_optional_fields", lambda *a, **kw: ("power.limit",))

    class _FakeProc:
        def __init__(self, rc, stdout="", stderr=""):
            self.returncode = rc
            self.stdout = stdout
            self.stderr = stderr

    # 1. Initial success
    monkeypatch.setattr(
        gpu_mod.subprocess,
        "run",
        lambda *a, **kw: _FakeProc(
            0,
            "0, GPU-20a1f202, Tesla T4, 580.178.04, 100, 13633, 15360, 1727, 50, 70.1, 70.0\n",
        ),
    )
    st = gpu_mod.CollectorState()
    assert gpu_mod.collect_once(output_path=out_path, state_path=state_path, state=st) is True
    first_ts = st.last_success_timestamp
    assert first_ts > 0
    text_ok = out_path.read_text(encoding="utf-8")
    assert "verdictum_gpu_collection_success 1" in text_ok
    assert "verdictum_gpu_utilization_ratio{" in text_ok
    assert "verdictum_gpu_power_limit_watts{" in text_ok
    assert not list(tmp_path.glob("*.tmp"))

    # 2. Subprocess failure preserves last_success_timestamp and omits hardware metrics
    time.sleep(0.02)
    monkeypatch.setattr(
        gpu_mod.subprocess,
        "run",
        lambda *a, **kw: _FakeProc(1, "", "NVIDIA-SMI has failed"),
    )
    assert gpu_mod.collect_once(output_path=out_path, state_path=state_path, state=st) is False
    assert st.last_success_timestamp == first_ts
    text_fail = out_path.read_text(encoding="utf-8")
    assert "verdictum_gpu_collection_success 0" in text_fail
    assert f"verdictum_gpu_last_success_timestamp_seconds {first_ts:.3f}" in text_fail
    assert "verdictum_gpu_utilization_ratio{" not in text_fail
    assert "verdictum_gpu_memory_used_bytes{" not in text_fail

    # 3. Timeout also fails cleanly without updating timestamp
    def _raise_timeout(*a, **kw):
        raise subprocess.TimeoutExpired(cmd="nvidia-smi", timeout=3.0)

    monkeypatch.setattr(gpu_mod.subprocess, "run", _raise_timeout)
    assert gpu_mod.collect_once(output_path=out_path, state_path=state_path, state=st) is False
    assert st.last_success_timestamp == first_ts

    # 4. Recovery restores hardware series and advances timestamp
    time.sleep(0.02)
    monkeypatch.setattr(
        gpu_mod.subprocess,
        "run",
        lambda *a, **kw: _FakeProc(
            0,
            "0, GPU-20a1f202, Tesla T4, 580.178.04, 42, 13633, 15360, 1727, 49, 68.0, 70.0\n",
        ),
    )
    assert gpu_mod.collect_once(output_path=out_path, state_path=state_path, state=st) is True
    assert st.last_success_timestamp > first_ts
    text_rec = out_path.read_text(encoding="utf-8")
    assert "verdictum_gpu_collection_success 1" in text_rec
    assert "verdictum_gpu_utilization_ratio{gpu_index=\"0\",gpu_uuid=\"GPU-20a1f202\"} 0.42" in text_rec
