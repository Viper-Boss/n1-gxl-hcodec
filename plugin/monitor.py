"""Sample N1 resource usage and calculate rates from cumulative engine counters."""

import os
from pathlib import Path


def host_sample(proc=Path("/proc")):
    try:
        counters = [int(value) for value in (proc / "stat").read_text().splitlines()[0].split()[1:9]]
        memory = {
            key: int(value.split()[0]) * 1024
            for key, value in (line.split(":", 1) for line in (proc / "meminfo").read_text().splitlines())
        }
        return sum(counters), sum(counters[3:5]), memory["MemTotal"], memory["MemAvailable"]
    except (OSError, ValueError, IndexError, KeyError):
        return None


def host_rates(previous, current):
    if current is None:
        return {}
    total, idle, memory, available = current
    result = {"memory_bytes": memory - available, "memory_total_bytes": memory}
    if previous and total > previous[0]:
        result["cpu_percent"] = max(0, min(100, 100 * (1 - (idle - previous[1]) / (total - previous[0]))))
    return result


def engine_rates(previous, current):
    seconds = (current["sample_ms"] - previous["sample_ms"]) / 1000
    if seconds <= 0:
        return {}

    def difference(key):
        return max(0, current[key] - previous[key])

    def rate(key):
        return difference(key) / seconds

    def stage(name, elapsed):
        frames = difference(name)
        return difference(elapsed) / frames / 1000 if frames else None

    return {
        "source_fps": rate("input_frames"),
        "source_mbps": rate("input_bytes") * 8 / 1_000_000,
        "hardware_fps": rate("hardware_decoded"),
        "hardware_ms": stage("hardware_decoded", "hardware_decode_us"),
        "software_fps": rate("cpu_decoded"),
        "software_ms": stage("cpu_decoded", "cpu_decode_us"),
        "cpu_workers_active": sum(new > old for old, new in zip(
            previous["cpu_worker_frames"], current["cpu_worker_frames"]
        )),
        "cpu_cores_equivalent": rate("cpu_time_us") / 1_000_000,
        "encoder_input_fps": rate("encoder_input_frames"),
        "encoded_fps": rate("h264_frames"),
        "encode_ms": stage("h264_frames", "h264_encode_us"),
        "h264_mbps": rate("h264_bytes") * 8 / 1_000_000,
        "encode_errors_per_second": rate("encode_errors") if "encode_errors" in current and "encode_errors" in previous else None,
        "drops_per_second": sum(rate(key) for key in (
            "mailbox_drops", "scheduler_drops", "decode_drops", "ready_drops"
        )) + (rate("encode_errors") if "encode_errors" in current and "encode_errors" in previous else 0),
    }


def transport_rates(previous, current):
    seconds = (current["rtp_sample_ms"] - previous["rtp_sample_ms"]) / 1000
    if seconds <= 0:
        return {}

    def delta(key):
        return max(0, current[key] - previous[key])

    frames = delta("rtp_frames")
    return {
        "packed_fps": frames / seconds,
        "packetization_ms": delta("rtp_payload_us") / frames / 1000 if frames else None,
        "sent_fps": delta("rtp_sent_frames") / seconds,
        "sent_packets_per_second": delta("rtp_packets") / seconds,
        "rtp_mbps": delta("rtp_bytes") * 8 / seconds / 1_000_000,
        "transport_drops_per_second": delta("rtp_queue_drops") / seconds,
    }

def process_sample(pid, now, proc=Path("/proc")):
    """Process CPU ticks and proportional memory of the engine, including RTC."""
    try:
        root = proc / str(pid)
        values = (root / "stat").read_text().rsplit(")", 1)[1].split()
        seconds = (int(values[11]) + int(values[12])) / os.sysconf("SC_CLK_TCK")
        identity = (pid, int(values[19]))
    except (OSError, IndexError, ValueError, AttributeError):
        return None
    pss = None
    try:
        for line in (root / "smaps_rollup").read_text().splitlines():
            if line.startswith("Pss:"):
                pss = int(line.split()[1]) * 1024
                break
    except (OSError, ValueError, IndexError):
        pass
    return identity, now, seconds, pss


def process_rates(previous, current):
    if not current:
        return {}
    identity, now, seconds, pss = current
    result = {"pss_bytes": pss}
    if previous and previous[0] == identity and now > previous[1] and seconds >= previous[2]:
        result["cpu_percent"] = 100 * (seconds - previous[2]) / (now - previous[1])
    return result
