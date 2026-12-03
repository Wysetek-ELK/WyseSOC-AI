#!/usr/bin/env python3
"""
Verdictum AI — Native NVIDIA GPU Prometheus Textfile Collector (VIM 1.0)

Collects physical NVIDIA GPU telemetry via `nvidia-smi` using Python's standard
library only and writes Prometheus exposition metrics atomically for Node
Exporter's textfile collector.

Design invariants:
- Read-only observational queries only; never modifies driver, clocks, or power.
- Discovers supported query fields via `--help-query-gpu` before querying
  optional fields.
- Never converts unsupported / N/A / invalid metrics into zero.
- Never refreshes `verdictum_gpu_last_success_timestamp_seconds` on failure.
- Never emits explicit sample timestamps in textfile metrics.
- Uses atomic temporary file + `os.replace()` and non-overlapping file lock.
"""

from __future__ import annotations

import argparse
import csv
import io
import logging
import math
import os
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

try:
    import fcntl
except ImportError:  # Windows unit-test environment
    fcntl = None  # type: ignore[assignment]

MIB_BYTES = 1048576
MHZ_HZ = 1_000_000
DEFAULT_TEXTFILE_DIR = "/var/lib/prometheus/node-exporter"
DEFAULT_OUTPUT_FILENAME = "verdictum_gpu.prom"
DEFAULT_STATE_FILENAME = ".verdictum_gpu_last_success"
DEFAULT_LOCK_FILENAME = ".verdictum_gpu_collector.lock"
DEFAULT_TIMEOUT_SECONDS = 3.0
ERROR_LOG_RATE_LIMIT_SECONDS = 30.0

INVALID_TOKENS = {
    "",
    "n/a",
    "na",
    "[n/a]",
    "[not supported]",
    "not supported",
    "[unknown error]",
    "unknown",
    "err!",
    "-",
    "null",
    "none",
}

REQUIRED_QUERY_FIELDS: Tuple[str, ...] = (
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
)

OPTIONAL_QUERY_FIELDS: Tuple[str, ...] = (
    "power.limit",
    "clocks.current.graphics",
    "clocks.current.memory",
    "utilization.memory",
    "ecc.errors.corrected.volatile.total",
    "ecc.errors.uncorrected.volatile.total",
    "pstate",
    "clocks_throttle_reasons.hw_thermal_slowdown",
    "clocks_throttle_reasons.sw_power_cap",
)

logger = logging.getLogger("verdictum_gpu_collector")


@dataclass
class GpuSample:
    index: str
    uuid: str
    name: str
    driver_version: str
    utilization_ratio: Optional[float] = None
    memory_used_bytes: Optional[int] = None
    memory_total_bytes: Optional[int] = None
    memory_free_bytes: Optional[int] = None
    temperature_celsius: Optional[float] = None
    power_watts: Optional[float] = None
    power_limit_watts: Optional[float] = None
    clock_graphics_hz: Optional[int] = None
    clock_memory_hz: Optional[int] = None
    memory_utilization_ratio: Optional[float] = None
    ecc_corrected_total: Optional[int] = None
    ecc_uncorrected_total: Optional[int] = None
    pstate_num: Optional[int] = None
    thermal_throttle_active: Optional[int] = None
    power_throttle_active: Optional[int] = None


@dataclass
class CollectorState:
    last_success_timestamp: float = 0.0
    last_error_log_monotonic: float = 0.0
    consecutive_failures: int = 0
    supported_optional_fields: Optional[Tuple[str, ...]] = None
    discovered_fields_at: float = 0.0


def escape_label_value(value: str) -> str:
    """Escape Prometheus label value per exposition format specification."""
    return (
        str(value)
        .replace("\\", "\\\\")
        .replace("\n", "\\n")
        .replace('"', '\\"')
    )


def parse_numeric_field(
    raw: Optional[str],
    *,
    min_value: Optional[float] = None,
    max_value: Optional[float] = None,
) -> Optional[float]:
    """Parse numeric field strictly; reject N/A, NaN, Inf, and out-of-range values."""
    if raw is None:
        return None
    cleaned = raw.strip()
    if cleaned.lower() in INVALID_TOKENS:
        return None
    # Guard against accidental units if driver ignores nounits
    token = cleaned.split()[0]
    if token.lower() in INVALID_TOKENS:
        return None
    try:
        val = float(token)
    except ValueError:
        return None
    if math.isnan(val) or math.isinf(val):
        return None
    if min_value is not None and val < min_value:
        return None
    if max_value is not None and val > max_value:
        return None
    return val


def parse_pstate(raw: Optional[str]) -> Optional[int]:
    if raw is None:
        return None
    cleaned = raw.strip().upper()
    if cleaned.lower() in INVALID_TOKENS:
        return None
    if cleaned.startswith("P") and cleaned[1:].isdigit():
        val = int(cleaned[1:])
        return val if 0 <= val <= 15 else None
    if cleaned.isdigit():
        val = int(cleaned)
        return val if 0 <= val <= 15 else None
    return None


def parse_active_flag(raw: Optional[str]) -> Optional[int]:
    if raw is None:
        return None
    cleaned = raw.strip().lower()
    if cleaned in INVALID_TOKENS:
        return None
    if cleaned in ("active", "true", "1", "yes"):
        return 1
    if cleaned in ("not active", "false", "0", "no"):
        return 0
    return None


def resolve_nvidia_smi_path(explicit_path: Optional[str] = None) -> Optional[str]:
    if explicit_path:
        if os.path.isfile(explicit_path) and os.access(explicit_path, os.X_OK):
            return explicit_path
        return None
    for candidate in ("/usr/bin/nvidia-smi", "/usr/local/bin/nvidia-smi"):
        if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
            return candidate
    return shutil.which("nvidia-smi")


def discover_supported_optional_fields(
    nvidia_smi_path: str,
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
) -> Tuple[str, ...]:
    """Query `nvidia-smi --help-query-gpu` to detect supported optional fields."""
    try:
        proc = subprocess.run(
            [nvidia_smi_path, "--help-query-gpu"],
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            check=False,
        )
        if proc.returncode != 0 or not proc.stdout:
            return ()
        help_text = proc.stdout
        supported: List[str] = []
        for field_name in OPTIONAL_QUERY_FIELDS:
            if f'"{field_name}"' in help_text or f" {field_name}" in help_text or f"\n{field_name}" in help_text:
                supported.append(field_name)
        return tuple(supported)
    except Exception:
        return ()


def parse_nvidia_smi_csv(
    csv_text: str,
    queried_fields: Sequence[str],
) -> List[GpuSample]:
    """Parse headerless nvidia-smi CSV output into validated GpuSample entries."""
    if not csv_text or not csv_text.strip():
        raise ValueError("Empty nvidia-smi CSV output")

    reader = csv.reader(io.StringIO(csv_text.strip()))
    samples: List[GpuSample] = []
    expected_len = len(queried_fields)

    for row_num, row in enumerate(reader, start=1):
        if not row or all(not cell.strip() for cell in row):
            continue
        if len(row) != expected_len:
            raise ValueError(
                f"Malformed CSV row {row_num}: expected {expected_len} columns, got {len(row)}"
            )

        rec: Dict[str, str] = {
            queried_fields[idx]: row[idx].strip() for idx in range(expected_len)
        }
        gpu_index = rec.get("index", "").strip()
        gpu_uuid = rec.get("uuid", "").strip()
        gpu_name = rec.get("name", "").strip()
        driver_ver = rec.get("driver_version", "").strip()

        if not gpu_index.isdigit() or not gpu_uuid or gpu_uuid.lower() in INVALID_TOKENS:
            raise ValueError(f"Invalid GPU identity on row {row_num}: index={gpu_index!r}, uuid={gpu_uuid!r}")

        util_pct = parse_numeric_field(rec.get("utilization.gpu"), min_value=0.0, max_value=100.0)
        mem_used_mib = parse_numeric_field(rec.get("memory.used"), min_value=0.0)
        mem_total_mib = parse_numeric_field(rec.get("memory.total"), min_value=1.0)
        mem_free_mib = parse_numeric_field(rec.get("memory.free"), min_value=0.0)

        # Cross-field VRAM sanity check
        if mem_used_mib is not None and mem_total_mib is not None and mem_used_mib > mem_total_mib * 1.01:
            mem_used_mib = None
        if mem_free_mib is not None and mem_total_mib is not None and mem_free_mib > mem_total_mib * 1.01:
            mem_free_mib = None

        temp_c = parse_numeric_field(rec.get("temperature.gpu"), min_value=-20.0, max_value=140.0)
        power_w = parse_numeric_field(rec.get("power.draw"), min_value=0.0, max_value=2000.0)
        power_lim_w = parse_numeric_field(rec.get("power.limit"), min_value=0.0, max_value=2000.0)
        clk_gfx_mhz = parse_numeric_field(rec.get("clocks.current.graphics"), min_value=0.0, max_value=10000.0)
        clk_mem_mhz = parse_numeric_field(rec.get("clocks.current.memory"), min_value=0.0, max_value=25000.0)
        mem_util_pct = parse_numeric_field(rec.get("utilization.memory"), min_value=0.0, max_value=100.0)
        ecc_corr = parse_numeric_field(rec.get("ecc.errors.corrected.volatile.total"), min_value=0.0)
        ecc_uncorr = parse_numeric_field(rec.get("ecc.errors.uncorrected.volatile.total"), min_value=0.0)

        sample = GpuSample(
            index=gpu_index,
            uuid=gpu_uuid,
            name=gpu_name or "NVIDIA GPU",
            driver_version=driver_ver or "unknown",
            utilization_ratio=round(util_pct / 100.0, 4) if util_pct is not None else None,
            memory_used_bytes=int(round(mem_used_mib * MIB_BYTES)) if mem_used_mib is not None else None,
            memory_total_bytes=int(round(mem_total_mib * MIB_BYTES)) if mem_total_mib is not None else None,
            memory_free_bytes=int(round(mem_free_mib * MIB_BYTES)) if mem_free_mib is not None else None,
            temperature_celsius=round(temp_c, 2) if temp_c is not None else None,
            power_watts=round(power_w, 3) if power_w is not None else None,
            power_limit_watts=round(power_lim_w, 3) if power_lim_w is not None else None,
            clock_graphics_hz=int(round(clk_gfx_mhz * MHZ_HZ)) if clk_gfx_mhz is not None else None,
            clock_memory_hz=int(round(clk_mem_mhz * MHZ_HZ)) if clk_mem_mhz is not None else None,
            memory_utilization_ratio=round(mem_util_pct / 100.0, 4) if mem_util_pct is not None else None,
            ecc_corrected_total=int(round(ecc_corr)) if ecc_corr is not None else None,
            ecc_uncorrected_total=int(round(ecc_uncorr)) if ecc_uncorr is not None else None,
            pstate_num=parse_pstate(rec.get("pstate")),
            thermal_throttle_active=parse_active_flag(rec.get("clocks_throttle_reasons.hw_thermal_slowdown")),
            power_throttle_active=parse_active_flag(rec.get("clocks_throttle_reasons.sw_power_cap")),
        )
        samples.append(sample)

    if not samples:
        raise ValueError("No valid GPU rows parsed from nvidia-smi output")
    return samples


def format_prometheus_metrics(
    *,
    samples: Optional[List[GpuSample]],
    collection_success: bool,
    last_success_timestamp: float,
    collection_duration_seconds: float,
) -> str:
    """
    Format GPU telemetry in Prometheus text exposition format (0.0.4).
    Omits hardware sample lines when collection fails so stale values are
    never exported as live readings.
    """
    lines: List[str] = [
        "# HELP verdictum_gpu_collection_success Whether the latest native NVIDIA GPU collection succeeded (1=success, 0=failure).",
        "# TYPE verdictum_gpu_collection_success gauge",
        f"verdictum_gpu_collection_success {1 if collection_success else 0}",
        "",
        "# HELP verdictum_gpu_last_success_timestamp_seconds Unix timestamp in seconds of the last successful GPU telemetry collection.",
        "# TYPE verdictum_gpu_last_success_timestamp_seconds gauge",
        f"verdictum_gpu_last_success_timestamp_seconds {last_success_timestamp:.3f}",
        "",
        "# HELP verdictum_gpu_collection_duration_seconds Duration of the latest GPU telemetry collection in seconds.",
        "# TYPE verdictum_gpu_collection_duration_seconds gauge",
        f"verdictum_gpu_collection_duration_seconds {max(0.0, collection_duration_seconds):.6f}",
    ]

    if not collection_success or not samples:
        lines.append("")
        return "\n".join(lines)

    def _lbl(s: GpuSample) -> str:
        return f'gpu_index="{escape_label_value(s.index)}",gpu_uuid="{escape_label_value(s.uuid)}"'

    lines.extend([
        "",
        "# HELP verdictum_gpu_info Static NVIDIA GPU metadata (value is always 1).",
        "# TYPE verdictum_gpu_info gauge",
    ])
    for s in samples:
        lines.append(
            f'verdictum_gpu_info{{gpu_index="{escape_label_value(s.index)}",'
            f'gpu_uuid="{escape_label_value(s.uuid)}",'
            f'gpu_name="{escape_label_value(s.name)}",'
            f'driver_version="{escape_label_value(s.driver_version)}"}} 1'
        )

    metric_specs: List[Tuple[str, str, str, str]] = [
        ("verdictum_gpu_utilization_ratio", "gauge", "GPU compute utilization ratio (0.0 to 1.0).", "utilization_ratio"),
        ("verdictum_gpu_memory_used_bytes", "gauge", "Physical GPU VRAM currently used in bytes.", "memory_used_bytes"),
        ("verdictum_gpu_memory_total_bytes", "gauge", "Total physical GPU VRAM capacity in bytes.", "memory_total_bytes"),
        ("verdictum_gpu_memory_free_bytes", "gauge", "Free physical GPU VRAM in bytes.", "memory_free_bytes"),
        ("verdictum_gpu_temperature_celsius", "gauge", "GPU core temperature in degrees Celsius.", "temperature_celsius"),
        ("verdictum_gpu_power_watts", "gauge", "GPU current power draw in watts.", "power_watts"),
        ("verdictum_gpu_power_limit_watts", "gauge", "GPU configured power limit in watts.", "power_limit_watts"),
        ("verdictum_gpu_clock_graphics_hertz", "gauge", "Current GPU graphics clock frequency in hertz.", "clock_graphics_hz"),
        ("verdictum_gpu_clock_memory_hertz", "gauge", "Current GPU memory clock frequency in hertz.", "clock_memory_hz"),
        ("verdictum_gpu_memory_utilization_ratio", "gauge", "GPU memory controller utilization ratio (0.0 to 1.0).", "memory_utilization_ratio"),
        ("verdictum_gpu_ecc_errors_corrected_total", "gauge", "Volatile corrected ECC error count reported by driver.", "ecc_corrected_total"),
        ("verdictum_gpu_ecc_errors_uncorrected_total", "gauge", "Volatile uncorrected ECC error count reported by driver.", "ecc_uncorrected_total"),
        ("verdictum_gpu_pstate", "gauge", "Current NVIDIA GPU performance state (P0=0..P15=15).", "pstate_num"),
        ("verdictum_gpu_thermal_throttle_active", "gauge", "Hardware thermal slowdown throttling active (1=active, 0=inactive).", "thermal_throttle_active"),
        ("verdictum_gpu_power_throttle_active", "gauge", "Software power cap throttling active (1=active, 0=inactive).", "power_throttle_active"),
    ]

    for metric_name, mtype, help_text, attr in metric_specs:
        emitted: List[str] = []
        for s in samples:
            val = getattr(s, attr)
            if val is not None:
                emitted.append(f"{metric_name}{{{_lbl(s)}}} {val}")
        if emitted:
            lines.extend(["", f"# HELP {metric_name} {help_text}", f"# TYPE {metric_name} {mtype}"])
            lines.extend(emitted)

    lines.append("")
    return "\n".join(lines)


def write_textfile_atomically(target_path: Path, content: str) -> None:
    """Write Prometheus textfile atomically in target directory with 0644 perms."""
    target_path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{target_path.name}.",
        suffix=".tmp",
        dir=str(target_path.parent),
    )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        try:
            os.chmod(tmp_path, 0o644)
        except OSError:
            pass
        os.replace(tmp_path, target_path)
    except Exception:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def load_last_success_timestamp(state_path: Path) -> float:
    try:
        if state_path.exists():
            val = float(state_path.read_text(encoding="utf-8").strip())
            if not math.isnan(val) and not math.isinf(val) and val >= 0.0:
                return val
    except Exception:
        pass
    return 0.0


def save_last_success_timestamp(state_path: Path, ts: float) -> None:
    write_textfile_atomically(state_path, f"{ts:.3f}\n")


def collect_once(
    *,
    output_path: Path,
    state_path: Path,
    nvidia_smi_path: Optional[str] = None,
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
    state: Optional[CollectorState] = None,
) -> bool:
    """Execute one bounded nvidia-smi query and atomically update the .prom file."""
    st = state or CollectorState(last_success_timestamp=load_last_success_timestamp(state_path))
    if st.last_success_timestamp <= 0.0:
        st.last_success_timestamp = load_last_success_timestamp(state_path)

    t0 = time.monotonic()
    resolved_smi = resolve_nvidia_smi_path(nvidia_smi_path)
    samples: Optional[List[GpuSample]] = None
    success = False
    error_reason: Optional[str] = None

    if not resolved_smi:
        error_reason = "nvidia-smi executable not found"
    else:
        if st.supported_optional_fields is None or (t0 - st.discovered_fields_at) > 3600.0:
            st.supported_optional_fields = discover_supported_optional_fields(
                resolved_smi, timeout_seconds=timeout_seconds
            )
            st.discovered_fields_at = t0

        queried_fields = list(REQUIRED_QUERY_FIELDS) + list(st.supported_optional_fields or ())
        cmd = [
            resolved_smi,
            f"--query-gpu={','.join(queried_fields)}",
            "--format=csv,noheader,nounits",
        ]
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=timeout_seconds,
                check=False,
            )
            if proc.returncode != 0:
                stderr_clean = (proc.stderr or "").strip().splitlines()[0] if proc.stderr else ""
                error_reason = f"nvidia-smi exited with code {proc.returncode}: {stderr_clean}".strip()
            else:
                samples = parse_nvidia_smi_csv(proc.stdout, queried_fields)
                success = True
        except subprocess.TimeoutExpired:
            error_reason = f"nvidia-smi timed out after {timeout_seconds:.1f}s"
        except Exception as exc:
            error_reason = f"{type(exc).__name__}: {exc}"

    duration_sec = time.monotonic() - t0
    if success:
        st.last_success_timestamp = time.time()
        st.consecutive_failures = 0
        try:
            save_last_success_timestamp(state_path, st.last_success_timestamp)
        except Exception as exc:
            logger.warning("Failed to persist GPU last-success state file: %s", exc)
    else:
        st.consecutive_failures += 1
        now_mono = time.monotonic()
        if (now_mono - st.last_error_log_monotonic) >= ERROR_LOG_RATE_LIMIT_SECONDS or st.consecutive_failures == 1:
            logger.error(
                "GPU collection failed (consecutive=%d): %s",
                st.consecutive_failures,
                error_reason,
            )
            st.last_error_log_monotonic = now_mono

    prom_text = format_prometheus_metrics(
        samples=samples,
        collection_success=success,
        last_success_timestamp=st.last_success_timestamp,
        collection_duration_seconds=duration_sec,
    )
    write_textfile_atomically(output_path, prom_text)
    return success


def acquire_non_overlapping_lock(lock_path: Path):
    """Acquire non-blocking exclusive advisory lock on Linux; return file handle or None."""
    if fcntl is None:
        return None
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    handle = open(lock_path, "a+", encoding="utf-8")
    try:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        return handle
    except BlockingIOError:
        handle.close()
        raise RuntimeError(f"Another verdictum_gpu_collector instance holds lock {lock_path}")


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Verdictum AI Native NVIDIA GPU Prometheus Collector")
    parser.add_argument("--textfile-dir", default=os.getenv("VERDICTUM_GPU_TEXTFILE_DIR", DEFAULT_TEXTFILE_DIR))
    parser.add_argument("--output-file", default=os.getenv("VERDICTUM_GPU_PROM_FILE", DEFAULT_OUTPUT_FILENAME))
    parser.add_argument("--nvidia-smi-path", default=os.getenv("VERDICTUM_NVIDIA_SMI_PATH"))
    parser.add_argument("--timeout", type=float, default=float(os.getenv("VERDICTUM_GPU_TIMEOUT_SEC", DEFAULT_TIMEOUT_SECONDS)))
    parser.add_argument("--interval", type=float, default=5.0, help="Loop interval in seconds when --once is not set.")
    parser.add_argument("--once", action="store_true", help="Collect once and exit (recommended with systemd timer).")
    parser.add_argument("--log-level", default=os.getenv("VERDICTUM_GPU_LOG_LEVEL", "INFO"))
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=getattr(logging, str(args.log_level).upper(), logging.INFO),
        format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
    )

    textfile_dir = Path(args.textfile_dir)
    output_path = textfile_dir / args.output_file
    state_path = textfile_dir / DEFAULT_STATE_FILENAME
    lock_path = textfile_dir / DEFAULT_LOCK_FILENAME

    try:
        lock_handle = acquire_non_overlapping_lock(lock_path)
    except RuntimeError as exc:
        logger.warning("%s; skipping overlapping run.", exc)
        return 0

    try:
        state = CollectorState(last_success_timestamp=load_last_success_timestamp(state_path))
        if args.once:
            ok = collect_once(
                output_path=output_path,
                state_path=state_path,
                nvidia_smi_path=args.nvidia_smi_path,
                timeout_seconds=args.timeout,
                state=state,
            )
            return 0 if ok else 1

        interval = max(1.0, float(args.interval))
        while True:
            loop_start = time.monotonic()
            collect_once(
                output_path=output_path,
                state_path=state_path,
                nvidia_smi_path=args.nvidia_smi_path,
                timeout_seconds=args.timeout,
                state=state,
            )
            elapsed = time.monotonic() - loop_start
            time.sleep(max(0.2, interval - elapsed))
    finally:
        if lock_handle is not None:
            try:
                if fcntl is not None:
                    fcntl.flock(lock_handle.fileno(), fcntl.LOCK_UN)
                lock_handle.close()
            except OSError:
                pass


if __name__ == "__main__":
    raise SystemExit(main())
