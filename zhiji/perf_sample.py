"""Windows read-only worker. Run inside the pet venv. One baseline and three intervals."""
from contextlib import ExitStack, suppress
from datetime import datetime
import json
import math
import os
from pathlib import Path
import re
import sys
import time

import psutil

MIB = 1024 ** 2
UNAVAILABLE = (ImportError, AttributeError, OSError, RuntimeError, ValueError, psutil.Error)


def windows_readers(stack):
    """Reuse the pet's non-Qt PDH reader. All handles stay on this worker thread."""
    pet_root = Path(sys.prefix).parent
    if (pet_root / "pet/gpu_monitor.py").is_file():
        sys.path.insert(0, str(pet_root))
    gpu = disk = None
    try:
        from pet.gpu_monitor import GpuReader, WindowsPdh
    except ImportError:
        return gpu, disk
    with suppress(*UNAVAILABLE):
        gpu = stack.enter_context(GpuReader())
    with suppress(*UNAVAILABLE):
        pdh = WindowsPdh()
        query = pdh.open_query()
        stack.callback(pdh.close_query, query)
        counter = pdh.add_counter(query, r"\PhysicalDisk(*)\% Idle Time")
        pdh.collect(query)
        disk = pdh, query, counter
    return gpu, disk


def disk_activity(disk):
    if disk is None:
        return None
    api, query, counter = disk
    api.collect(query)
    _, size, _, _ = api.counter_array(counter)
    if not 0 < size <= 1024 ** 2:
        return None
    status, _, _, rows = api.counter_array(counter, size)
    if status:
        return None
    # A name like '0 C: E:' is ONE physical disk. Exclude the aggregate row.
    busy = [min(100., max(0., 100. - idle)) for name, code, idle in rows
            if name and name != "_Total" and code in (0, 1) and math.isfinite(idle)]
    return max(busy, default=None)


def disk_bytes():
    with suppress(*UNAVAILABLE):
        item = psutil.disk_io_counters(nowrap=False)
        if item:
            return time.monotonic(), item.read_bytes, item.write_bytes
    return None


def rates(before, after):
    if before and after and after[0] > before[0]:
        seconds = after[0] - before[0]
        if after[1] >= before[1] and after[2] >= before[2]:
            return [(after[k] - before[k]) / seconds / MIB for k in (1, 2)]
    return None, None


def processes():
    """Use fresh process identities so a reused PID cannot inherit an older CPU time."""
    rows = {}
    skipped = 0
    for pid in psutil.pids():
        if pid in (0, os.getpid()):
            continue
        try:
            proc = psutil.Process(pid)
            with proc.oneshot():
                ident = pid, proc.create_time()
                cpu = proc.cpu_times()
                when = time.monotonic()
                rss = proc.memory_info().rss
                name = re.sub(r"[^\w .()+-]", "_", proc.name())[:48]
                rows[ident] = (when, cpu.user + cpu.system, rss, name)
        except (psutil.Error, OSError):
            skipped += 1
    return rows, skipped


def rank(before, after, cores):
    by_cpu, by_memory = [], []
    for key, (when, cpu, rss, name) in after.items():
        label = f"{name} ({key[0]})"
        by_memory.append((rss / MIB, label))
        if key in before and cores:
            start, base, _, _ = before[key]
            if when > start and cpu >= base:
                share = 100 * (cpu - base) / (when - start) / cores
                if 0.05 <= share <= 100:
                    by_cpu.append((share, label))
    return sorted(by_cpu, reverse=True)[:3], sorted(by_memory, reverse=True)[:3]


def sample():
    with ExitStack() as stack:
        gpu, disk = windows_readers(stack)
        if gpu:
            with suppress(*UNAVAILABLE):
                gpu.read()  # Prime rate counters before timing the first interval.
        first, skip1 = processes()
        with suppress(*UNAVAILABLE):
            if disk:
                disk[0].collect(disk[1])
        cores = psutil.cpu_count(logical=True)
        psutil.cpu_percent(interval=None, percpu=True)
        initial = disk_bytes()
        started = time.monotonic()
        points = []
        for i in range(1, 4):
            time.sleep(max(0, started + i - time.monotonic()))
            cpu = psutil.cpu_percent(interval=None, percpu=True)
            memory = psutil.virtual_memory()
            point = dict(cpu=sum(cpu)/len(cpu), core=max(cpu), ram=memory.percent,
                         free_gib=memory.available/2**30, gpu=None, disk=None)
            with suppress(*UNAVAILABLE):
                point["disk"] = disk_activity(disk)
            if gpu:
                with suppress(*UNAVAILABLE):
                    reading = gpu.read()
                    if reading.state == "ok" and reading.percent is not None and math.isfinite(reading.percent):
                        point["gpu"] = reading.percent
            points.append(point)
        read, write = rates(initial, disk_bytes())
        seconds = time.monotonic() - started
        end = datetime.now().strftime("%H:%M:%S")
        last, skip2 = processes()
        cpu_top, rss_top = rank(first, last, cores)
    return dict(end=end, seconds=seconds, points=points, read=read, write=write,
                cpu_top=cpu_top, rss_top=rss_top, skipped=skip1+skip2, cores=cores)


if __name__ == "__main__":
    print(json.dumps(sample(), allow_nan=False))
