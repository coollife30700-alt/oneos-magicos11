#!/usr/bin/env python3
"""
Stream-relay Honor MagicOS 11 OTA (8.15 GB) from Honor Seoul CDN to GitHub Release
in 700 MiB chunks, keeping local disk usage <= 700 MiB at all times.
"""
import concurrent.futures
import hashlib
import json
import os
import subprocess
import sys
import time

URL = "https://update.hihonorcdn.com/TDS/data/bl/files/v942015/f1/full/update_full_base.zip"
TOTAL_SIZE = 8153434229
FULL_SHA256 = "2ef3c24f0cb29ed7e4f055b2f3520b085b53e95ca2fe95d9c20f096c189a9531"
REPO = "coollife30700-alt/oneos-magicos11"
TAG = "ota-ptp-n49-11.0.0.123"
CHUNK_SIZE = 700 * 1024 * 1024  # 700 MiB -> 12 chunks
SUB_SIZE = 16 * 1024 * 1024     # 16 MiB per parallel curl range request
WORKERS = 6
TEMP_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "_tmp_relay")


def run(cmd, check=True):
    return subprocess.run(cmd, check=check, text=True, capture_output=True)


def ensure_release():
    r = run(["gh", "release", "view", TAG, "--repo", REPO, "--json", "assets"], check=False)
    if r.returncode != 0:
        print(f"Creating GitHub release {TAG}...", flush=True)
        run([
            "gh", "release", "create", TAG,
            "--repo", REPO,
            "--title", "MagicOS 11 OTA Source (PTP-N49 11.0.0.123)",
            "--notes", f"Split mirror of official Honor Magic7 Pro PTP-N49 11.0.0.123 update_full_base.zip (SHA-256: {FULL_SHA256}).",
            "--prerelease",
        ])
        return {}
    data = json.loads(r.stdout)
    return {a["name"]: a["size"] for a in data.get("assets", [])}


def fetch_subrange(start, end, retries=8):
    expected = end - start + 1
    for attempt in range(1, retries + 1):
        p = subprocess.run(
            [
                "curl.exe", "-sS", "-f", "--http1.1",
                "-A", "curl/8.13.0",
                "-r", f"{start}-{end}",
                "--connect-timeout", "15",
                "--max-time", "120",
                URL,
            ],
            capture_output=True,
        )
        if p.returncode == 0 and len(p.stdout) == expected:
            return start, p.stdout
        print(
            f"  [retry {attempt}/{retries}] range {start}-{end} rc={p.returncode} got={len(p.stdout)}/{expected}",
            flush=True,
        )
        time.sleep(min(2 * attempt, 10))
    raise RuntimeError(f"Failed range {start}-{end} after {retries} retries")


def download_chunk(chunk_idx, chunk_start, chunk_end, out_path):
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    chunk_len = chunk_end - chunk_start + 1
    ranges = []
    pos = chunk_start
    while pos <= chunk_end:
        e = min(pos + SUB_SIZE - 1, chunk_end)
        ranges.append((pos, e))
        pos = e + 1

    t0 = time.time()
    # Pre-create file and write each subrange at its exact offset
    with open(out_path, "wb") as f:
        f.truncate(chunk_len)

    done_bytes = 0
    with open(out_path, "r+b") as f:
        with concurrent.futures.ThreadPoolExecutor(max_workers=WORKERS) as ex:
            futs = [ex.submit(fetch_subrange, s, e) for s, e in ranges]
            for fut in concurrent.futures.as_completed(futs):
                s, buf = fut.result()
                f.seek(s - chunk_start)
                f.write(buf)
                done_bytes += len(buf)
    elapsed = time.time() - t0
    speed = done_bytes / max(elapsed, 0.1) / (1024 * 1024)
    actual_sz = os.path.getsize(out_path)
    if actual_sz != chunk_len:
        raise RuntimeError(f"Chunk size mismatch: {actual_sz} != {chunk_len}")
    print(f"  Downloaded chunk {chunk_idx:02d} ({chunk_len / (1024*1024):.1f} MiB) in {elapsed:.1f}s ({speed:.1f} MiB/s)", flush=True)


def upload_chunk(out_path):
    t0 = time.time()
    for attempt in range(1, 5):
        r = run(["gh", "release", "upload", TAG, out_path, "--repo", REPO, "--clobber"], check=False)
        if r.returncode == 0:
            elapsed = time.time() - t0
            sz = os.path.getsize(out_path) / (1024 * 1024)
            print(f"  Uploaded {os.path.basename(out_path)} in {elapsed:.1f}s ({sz / max(elapsed, 0.1):.1f} MiB/s)", flush=True)
            return
        print(f"  [upload retry {attempt}/4] {r.stderr.strip()}", flush=True)
        time.sleep(5 * attempt)
    raise RuntimeError(f"Failed to upload {out_path}")


def main():
    os.makedirs(TEMP_DIR, exist_ok=True)
    existing = ensure_release()
    num_chunks = (TOTAL_SIZE + CHUNK_SIZE - 1) // CHUNK_SIZE
    print(f"Total: {TOTAL_SIZE} bytes -> {num_chunks} chunks of {CHUNK_SIZE // (1024*1024)} MiB", flush=True)

    for idx in range(num_chunks):
        c_start = idx * CHUNK_SIZE
        c_end = min(c_start + CHUNK_SIZE - 1, TOTAL_SIZE - 1)
        c_len = c_end - c_start + 1
        name = f"update_full_base.zip.part{idx:02d}"
        if existing.get(name) == c_len:
            print(f"[{idx+1}/{num_chunks}] {name} already uploaded ({c_len} bytes) -> skipping", flush=True)
            continue

        out_path = os.path.join(TEMP_DIR, name)
        print(f"[{idx+1}/{num_chunks}] Relaying {name} ({c_start}..{c_end})...", flush=True)
        try:
            download_chunk(idx, c_start, c_end, out_path)
            upload_chunk(out_path)
        finally:
            if os.path.exists(out_path):
                os.remove(out_path)

    print("All chunks uploaded cleanly! Removing temp dir.", flush=True)
    try:
        os.rmdir(TEMP_DIR)
    except OSError:
        pass


if __name__ == "__main__":
    main()
