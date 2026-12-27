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
        info = {"memory_available_bytes": memory["MemAvailable"]}
        for source, key in (("CmaFree", "cma_free_bytes"), ("CmaTotal", "cma_total_bytes")):
            if source in memory:
                info[key] = memory[source]
        try:
            temp = int(Path("/sys/class/thermal/thermal_zone0/temp").read_text())
            if 0 <= temp <= 150_000:
                info["temperature_c"] = temp / 1000
        except (OSError, ValueError):
            pass
        return sum(counters), sum(counters[3:5]), memory["MemTotal"], memory["MemAvailable"], info
    except (OSError, ValueError, IndexError, KeyError):
        return None


def host_rates(previous, current):
    if current is None:
        return {}
    total, idle, memory, available, *extra = current
    result = {"memory_bytes": memory - available, "memory_total_bytes": memory}
    if extra:
        result.update(extra[0])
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
        "drop_rates": {key: rate(key) for key in ("mailbox_drops", "scheduler_drops",
                        "decode_drops", "ready_drops", "encode_errors")
                       if key in previous and key in current},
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
        **{key: current[key] for key in ("rtp_timeouts", "rtp_recoveries", "rtp_waiting",
                                        "rtp_queue_peak", "rtp_queue_limit", "rtp_send_max_us",
                                        "rtp_write_errors", "rtp_queue_drops")
           if type(current.get(key)) is int and current[key] >= 0},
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


class RunSummary:
    """One process lifetime. Only aggregate numbers survive stop, in RAM."""
    def __init__(self):
        self.last = {}
        self.peak = self.worst = 0
        self.total_p = self.late_p = self.total_p1 = self.late_p1 = 0
        self.cma_min = self.hot = None
        self.frames = self.errors = self.elapsed = self.size = self.dropped = 0
        self.rtp_drops = self.rtp_timeouts = 0

    def host(self, info):
        free = info.get("cma_free_bytes")
        temp = info.get("temperature_c")
        if free is not None:
            self.cma_min = min(self.cma_min, free) if self.cma_min is not None else free
        if temp is not None:
            self.hot = max(self.hot, temp) if self.hot is not None else temp

    def observe(self, sample, rates):
        keys = ("sample_ms", "h264_frames", "h264_bytes", "encode_errors", "mailbox_drops",
                "scheduler_drops", "decode_drops", "ready_drops")
        if not all(type(sample.get(k, 0)) is int and sample.get(k, 0) >= 0 for k in keys):
            return
        if sample["sample_ms"] < self.elapsed or sample.get("h264_frames", 0) < self.frames:
            return
        self.elapsed = sample["sample_ms"]
        self.frames = sample.get("h264_frames", 0)
        self.size = sample.get("h264_bytes", 0)
        self.errors = sample.get("encode_errors", 0)
        self.dropped = sum(sample.get(k, 0) for k in keys[4:])
        if rates.get("h264_mbps") is not None:
            self.peak = max(self.peak, rates["h264_mbps"])

    def window(self, data):
        keys = ("hcodec_window", "fps", "p_frames", "p_late", "p1_frames", "p1_late",
                "p_max_us", "p95_us", "p1_max_us", "idr_frames", "idr_max_us",
                "p_cpu", "p_hw", "p_cpu_us", "p_hw_us", "idr_bytes", "p_bytes")
        if not all(type(data.get(k)) is int and 0 <= data[k] <= 2**53 - 1 for k in keys):
            return
        if not (1 <= data["fps"] <= 60 and data["p1_late"] <= data["p1_frames"] <= data["p_frames"]
                and data["p1_late"] <= data["p_late"] <= data["p_frames"]
                and data["p_cpu"] + data["p_hw"] == data["p_frames"]
                and data["p95_us"] <= data["p_max_us"]
                and data["p1_max_us"] <= data["p_max_us"]
                and data["hcodec_window"] > self.last.get("hcodec_window", 0)):
            return
        self.last = {k: data[k] for k in keys}
        for part in ("submit_us", "capture_us", "output_us", "finish_us"):
            if type(data.get(part)) is int and 0 <= data[part] <= data["p_max_us"]:
                self.last[part] = data[part]
        self.worst = max(self.worst, data["p_max_us"])
        self.total_p += data["p_frames"]
        self.late_p += data["p_late"]
        self.total_p1 += data["p1_frames"]
        self.late_p1 += data["p1_late"]

    def snapshot(self):
        return {
            "frames": self.frames, "elapsed_ms": self.elapsed,
            "mean_fps": 1000 * self.frames / self.elapsed if self.elapsed else None,
            "mean_mbps": .008 * self.size / self.elapsed if self.elapsed else None,
            "peak_mbps": self.peak or None, "errors": self.errors, "drops": self.dropped,
            "p_frames": self.total_p, "p_late": self.late_p, "p1_frames": self.total_p1,
            "p1_late": self.late_p1, "p_max_us": self.worst or None,
            "cma_min_bytes": self.cma_min, "temperature_max_c": self.hot,
            "rtp_drops": self.rtp_drops, "rtp_timeouts": self.rtp_timeouts,
        }
