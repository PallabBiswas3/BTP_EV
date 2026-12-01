"""Run poster experiments as separate processes, several at a time.

Each job is its own `run_pricing.py` process (each with its own forecast worker pool); at most
--concurrent jobs run at once so the 12 logical CPUs are not oversubscribed. A job whose
result file already exists with status "ok" is skipped, so the queue can be restarted.

    python -u poster/experiments/launch_queue.py --concurrent 2 jobs.txt
where each line of jobs.txt is:  <tag> <run_pricing.py arguments...>
"""
import argparse
import json
import shlex
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "poster" / "experiments" / "run_pricing.py"
RESULTS = ROOT / "poster" / "results"


def done(tag):
    path = RESULTS / f"{tag}.json"
    try:
        return json.loads(path.read_text()).get("status") == "ok"
    except (OSError, ValueError):
        return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("jobs")
    ap.add_argument("--concurrent", type=int, default=2)
    args = ap.parse_args()
    jobs = []
    for line in Path(args.jobs).read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            tag, *rest = shlex.split(line)
            if not done(tag):
                jobs.append((tag, rest))
    (RESULTS / "logs").mkdir(parents=True, exist_ok=True)
    running = []
    while jobs or running:
        still = []
        for tag, proc, log in running:
            if proc.poll() is None:
                still.append((tag, proc, log))
            else:
                log.close()
                print(f"{time.strftime('%H:%M:%S')} finished {tag} (exit {proc.returncode})", flush=True)
        running = still
        while jobs and len(running) < args.concurrent:
            tag, rest = jobs.pop(0)
            log = open(RESULTS / "logs" / f"{tag}.log", "w")
            proc = subprocess.Popen([sys.executable, "-u", str(RUNNER), "--tag", tag, *rest],
                                    stdout=log, stderr=subprocess.STDOUT, cwd=ROOT)
            running.append((tag, proc, log))
            print(f"{time.strftime('%H:%M:%S')} started {tag}", flush=True)
        time.sleep(5)
    print(f"{time.strftime('%H:%M:%S')} queue finished", flush=True)


if __name__ == "__main__":
    main()
