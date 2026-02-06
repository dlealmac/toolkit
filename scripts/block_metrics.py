#!/usr/bin/env python3
"""
Block metrics tool for RSKj.

Collects block data from logs and RPC, plots it, and prints statistics.

Usage examples:
    # Collect data and save to JSON
    python3 block_metrics.py --host node.example.com \\
        --from-block 84400 --to-block 84420 --collect --output-json metrics.json

    # Plot and print stats from existing JSON
    python3 block_metrics.py --host node.example.com \\
        --from-block 84400 --to-block 84420 --plot --stats --input-json metrics.json

    # Run all operations (collect + plot + stats) in memory
    python3 block_metrics.py --host node.example.com \\
        --from-block 84400 --to-block 84420 --all
"""

import argparse
import json
import os
import re
import statistics
import subprocess
import sys
import urllib.request


# Helper functions
def derive_ssh_host(hostname):
    """Derive SSH host from hostname (ubuntu@<hostname>)."""
    return f"ubuntu@{hostname}"


def derive_rpc_url(hostname):
    """Derive RPC URL from hostname (http://<hostname>:4444)."""
    return f"http://{hostname}:4444"


# Log parsing utilities
def parse_log_timestamp(line):
    """Extract log timestamp from line (e.g. '2026-02-05-03:26:32.343').

    Handles both plain log lines and zgrep output with filename prefix.
    Returns None if no timestamp found.
    """
    m = re.search(r'(\d{4}-\d{2}-\d{2}-\d{2}:\d{2}:\d{2}\.\d+)', line)
    return m.group(1) if m else None


def parse_log_lines(lines, from_block, to_block):
    """Parse log lines and extract block timing data and flush events.

    Args:
        lines: Iterable of log lines to parse
        from_block: First block number (inclusive)
        to_block: Last block number (inclusive)

    Returns:
        Tuple of (log_data, flush_events) where:
        - log_data: dict mapping block_num to timing info
        - flush_events: list of flush event dicts with timestamp and duration
    """
    log_data = {}
    flush_events = []

    exec_pattern = re.compile(
        r'\[blockchain\].*num: \[(\d+)\].*'
        r'executed after.*\[(\d+\.\d+)\]'
    )
    proc_pattern = re.compile(
        r'\[blockchain\].*num: \[(\d+)\].*'
        r'processed after.*\[(\d+\.\d+)\].*IMPORTED_BEST'
    )
    flush_pattern = re.compile(
        r'\[datasourcewithcache\].*datasource flush.*\[(\d+\.\d+)\]'
    )

    for line in lines:
        log_ts = parse_log_timestamp(line)

        if '[blockchain]' in line:
            m = exec_pattern.search(line)
            if m:
                block_num = int(m.group(1))
                if from_block <= block_num <= to_block:
                    log_data.setdefault(block_num, {})[
                        'execution_time_seconds'
                    ] = float(m.group(2))
                continue

            m = proc_pattern.search(line)
            if m:
                block_num = int(m.group(1))
                if from_block <= block_num <= to_block:
                    entry = log_data.setdefault(block_num, {})
                    entry['processing_time_seconds'] = float(m.group(2))
                    entry['log_timestamp'] = log_ts
                continue

        if '[datasourcewithcache]' in line:
            m = flush_pattern.search(line)
            if m and log_ts:
                flush_events.append({
                    'log_timestamp': log_ts,
                    'duration': float(m.group(1)),
                })

    return log_data, flush_events


def assign_flush_to_blocks(log_data, flush_events, from_block, to_block):
    """Assign flush events to blocks based on log timestamp ordering.

    A flush belongs to block N if flush_ts <= block_N_ts
    and flush_ts > block_(N-1)_ts.

    Args:
        log_data: dict mapping block_num to timing info (must have log_timestamp)
        flush_events: list of flush event dicts with log_timestamp and duration
        from_block: First block number (inclusive)
        to_block: Last block number (inclusive)

    Returns:
        dict mapping block_num to total flush duration in seconds
    """
    # Build sorted list of (log_timestamp, block_num) for blocks in range
    block_timestamps = []
    for block_num in range(from_block, to_block + 1):
        entry = log_data.get(block_num, {})
        log_ts = entry.get('log_timestamp')
        if log_ts:
            block_timestamps.append((log_ts, block_num))

    block_timestamps.sort(key=lambda x: x[0])

    # For each flush, find which block it belongs to
    flush_per_block = {}
    for flush in flush_events:
        flush_ts = flush['log_timestamp']
        assigned_block = None
        for log_ts, block_num in block_timestamps:
            if flush_ts <= log_ts:
                assigned_block = block_num
                break
        if assigned_block is not None:
            flush_per_block.setdefault(assigned_block, 0.0)
            flush_per_block[assigned_block] += flush['duration']

    return flush_per_block


def fetch_log_data(ssh_host, from_block, to_block):
    """Fetch and parse execution/processing times from remote RSK logs via SSH.

    Args:
        ssh_host: SSH host string (e.g., 'ubuntu@hostname')
        from_block: First block number (inclusive)
        to_block: Last block number (inclusive)

    Returns:
        Tuple of (log_data, flush_per_block) where:
        - log_data: dict mapping block_num to timing info
        - flush_per_block: dict mapping block_num to flush duration
    """
    log_data = {}
    flush_events = []
    log_dir = "/var/log/rsk"
    grep_pat = (
        "executed after\\|"
        "processed after.*IMPORTED_BEST\\|"
        "datasourcewithcache"
    )

    # Search current log file
    print("  Searching rsk.log...")
    cmd = [
        "ssh", ssh_host,
        f"grep '{grep_pat}' {log_dir}/rsk.log"
    ]
    result = subprocess.run(
        cmd, capture_output=True, text=True
    )
    if result.returncode not in (0, 1):
        print(
            f"WARNING: SSH command failed: "
            f"{result.stderr.strip()}",
            file=sys.stderr,
        )

    parsed_data, parsed_flush = parse_log_lines(
        result.stdout.splitlines(),
        from_block, to_block,
    )
    log_data.update(parsed_data)
    flush_events.extend(parsed_flush)

    # Check for missing blocks
    expected = set(range(from_block, to_block + 1))
    missing = expected - set(log_data.keys())
    if not missing:
        flush_per_block = assign_flush_to_blocks(
            log_data, flush_events, from_block, to_block
        )
        return log_data, flush_per_block

    print(
        f"  {len(missing)} blocks missing timing data, "
        f"searching rotated logs..."
    )

    # When the corresponding log entries is not in rsk.log,
    # we need to search the rotated logs
    list_cmd = [
        "ssh", ssh_host,
        f"ls {log_dir}/*.log.gz 2>/dev/null"
    ]
    list_result = subprocess.run(
        list_cmd, capture_output=True, text=True
    )
    gz_files = list_result.stdout.strip().splitlines()
    if not gz_files:
        flush_per_block = assign_flush_to_blocks(
            log_data, flush_events, from_block, to_block
        )
        return log_data, flush_per_block

    # Search all .gz files in a single SSH call
    gz_list = " ".join(gz_files)
    cmd = [
        "ssh", ssh_host,
        f"zgrep '{grep_pat}' {gz_list}"
    ]
    result = subprocess.run(
        cmd, capture_output=True, text=True
    )
    if result.returncode not in (0, 1):
        print(
            f"WARNING: zgrep failed: "
            f"{result.stderr.strip()}",
            file=sys.stderr,
        )

    parsed_data, parsed_flush = parse_log_lines(
        result.stdout.splitlines(),
        from_block, to_block,
    )
    log_data.update(parsed_data)
    flush_events.extend(parsed_flush)

    still_missing = expected - set(log_data.keys())
    if still_missing:
        print(
            f"  Still missing timing data for "
            f"{len(still_missing)} blocks after "
            f"searching rotated logs"
        )

    flush_per_block = assign_flush_to_blocks(
        log_data, flush_events, from_block, to_block
    )
    return log_data, flush_per_block


# RPC utilities
def rpc_call(rpc_url, method, params):
    """Make a JSON-RPC call.

    Args:
        rpc_url: RPC endpoint URL
        method: RPC method name
        params: List of parameters

    Returns:
        Result from the RPC response
    """
    payload = json.dumps({
        "jsonrpc": "2.0",
        "method": method,
        "params": params,
        "id": 1,
    }).encode()
    req = urllib.request.Request(
        rpc_url,
        data=payload,
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req) as resp:
        return json.loads(resp.read())["result"]


def fetch_block_rpc(rpc_url, block_number):
    """Fetch block data from RPC and extract relevant fields.

    Args:
        rpc_url: RPC endpoint URL
        block_number: Block number to fetch

    Returns:
        dict with block info or None if block not found
    """
    hex_num = hex(block_number)
    block = rpc_call(rpc_url, "eth_getBlockByNumber", [hex_num, False])
    if block is None:
        return None
    return {
        "block_number": int(block["number"], 16),
        "block_hash": block["hash"],
        "timestamp": int(block["timestamp"], 16),
        "gas_limit": int(block["gasLimit"], 16),
        "gas_used": int(block["gasUsed"], 16),
        "miner": block["miner"],
        "difficulty": int(block["difficulty"], 16),
        "total_difficulty": int(
            block["totalDifficulty"], 16
        ),
        "tx_count": len(block.get("transactions", [])),
        "uncle_count": len(block.get("uncles", [])),
    }


# Data collection utilities
def collect_block_metrics(hostname, from_block, to_block):
    """Collect block metrics by combining RPC data and log-parsed timing data.

    Args:
        hostname: Node hostname (used to derive SSH host and RPC URL)
        from_block: First block number (inclusive)
        to_block: Last block number (inclusive)

    Returns:
        List of block metric dicts
    """
    ssh_host = derive_ssh_host(hostname)
    rpc_url = derive_rpc_url(hostname)

    # Step 1: Fetch log data
    print(f"Fetching log data from {ssh_host}...")
    log_data, flush_per_block = fetch_log_data(
        ssh_host, from_block, to_block
    )
    print(f"  Found log data for {len(log_data)} blocks")
    print(f"  Found flush data for {len(flush_per_block)} blocks")

    # Step 2: Fetch RPC data and merge
    print(f"Fetching RPC data from {rpc_url}...")
    # Get previous block timestamp for generation time
    prev_block = fetch_block_rpc(rpc_url, from_block - 1)
    prev_ts = prev_block["timestamp"] if prev_block else None

    results = []
    total = to_block - from_block + 1
    for i, block_num in enumerate(range(from_block, to_block + 1)):
        if (i + 1) % 10 == 0 or i == 0 or i == total - 1:
            print(f"  Fetching block {block_num} ({i + 1}/{total})")

        block_info = fetch_block_rpc(rpc_url, block_num)
        if block_info is None:
            print(f"WARNING: Block {block_num} not found via RPC", file=sys.stderr)
            prev_ts = None
            continue

        if prev_ts is not None:
            block_info["block_generation_time"] = (
                block_info["timestamp"] - prev_ts
            )
        else:
            block_info["block_generation_time"] = None
        prev_ts = block_info["timestamp"]

        timing = log_data.get(block_num, {})
        if not timing:
            print(f"WARNING: No log timing data for block {block_num}", file=sys.stderr)

        block_info["processing_time_seconds"] = timing.get("processing_time_seconds")
        block_info["execution_time_seconds"] = timing.get("execution_time_seconds")
        block_info["datasource_flush_seconds"] = flush_per_block.get(block_num)
        results.append(block_info)

    return results


# Plotting utilities
def plot_block_metrics(data, output_path):
    """Generate a stacked subplot PNG from block metrics data.

    Args:
        data: List of block metric dicts
        output_path: Path to save the PNG file
    """
    import matplotlib.pyplot as plt

    blocks = [d["block_number"] for d in data]
    gas_limit = [d["gas_limit"] for d in data]
    gas_used = [d["gas_used"] for d in data]
    difficulty = [d["difficulty"] for d in data]
    uncle_count = [d["uncle_count"] for d in data]
    gen_time = [d.get("block_generation_time") for d in data]
    proc_time = [
        d["processing_time_seconds"] * 1000
        if d["processing_time_seconds"] is not None
        else None
        for d in data
    ]
    exec_time = [
        d["execution_time_seconds"] * 1000
        if d["execution_time_seconds"] is not None
        else None
        for d in data
    ]
    flush_time = [
        d.get("datasource_flush_seconds", 0) * 1000
        if d.get("datasource_flush_seconds") is not None
        else 0
        for d in data
    ]

    fig, (ax1, ax2, ax3, ax4, ax5) = plt.subplots(
        5, 1, sharex=True, figsize=(14, 12),
    )
    fig.suptitle("Block Metrics", fontsize=14)

    # Gas subplot
    ax1.plot(blocks, gas_limit, color="#2196F3", label="gas_limit")
    ax1.plot(blocks, gas_used, color="#FF9800", label="gas_used")
    ax1.set_ylabel("Gas")
    ax1.legend(loc="upper right")
    ax1.grid(True, alpha=0.3)

    # Difficulty subplot
    ax2.plot(blocks, difficulty, color="#9C27B0", label="difficulty")
    ax2.set_ylabel("Difficulty")
    ax2.legend(loc="upper right")
    ax2.grid(True, alpha=0.3)

    # Block generation time subplot
    ax3.plot(
        blocks, gen_time, color="#795548",
        label="block_generation_time",
    )
    ax3.set_ylabel("Gen Time (s)")
    ax3.legend(loc="upper right")
    ax3.grid(True, alpha=0.3)

    # Timing subplot
    ax4.plot(
        blocks, proc_time, color="#4CAF50",
        label="processing_time",
    )
    ax4.plot(
        blocks, exec_time, color="#F44336",
        label="execution_time",
    )
    ax4.bar(
        blocks, flush_time, color="#2196F3",
        label="datasource_flush", width=0.8, alpha=0.7,
    )
    ax4.set_ylabel("Time (ms)")
    ax4.legend(loc="upper right")
    ax4.grid(True, alpha=0.3)

    # Uncle count subplot
    ax5.bar(
        blocks, uncle_count, color="#E91E63",
        label="uncle_count", width=0.8,
    )
    ax5.set_ylabel("Uncles")
    ax5.set_xlabel("Block Number")
    ax5.legend(loc="upper right")
    ax5.grid(True, alpha=0.3)

    plt.tight_layout()
    plt.savefig(output_path, dpi=150)
    print(f"Saved plot to {output_path}")


# Stats utilities
def compute_stats(values):
    """Compute min, max, avg, median for a list of values.

    Args:
        values: List of numeric values (None values are filtered out)

    Returns:
        dict with min, max, avg, median keys, or None if no valid values
    """
    filtered = [v for v in values if v is not None]
    if not filtered:
        return None
    return {
        "min": min(filtered),
        "max": max(filtered),
        "avg": statistics.mean(filtered),
        "median": statistics.median(filtered),
    }


def print_stats(name, values, unit=""):
    """Print min, max, avg, median for a list of values.

    Args:
        name: Name of the metric
        values: List of numeric values
        unit: Unit string to append to values
    """
    stats = compute_stats(values)
    if stats is None:
        print(f"  {name}: no data")
        return
    u = f" {unit}" if unit else ""
    print(f"  {name}:")
    print(f"    min: {stats['min']:,.2f}{u}")
    print(f"    max: {stats['max']:,.2f}{u}")
    print(f"    avg: {stats['avg']:,.2f}{u}")
    print(f"    median: {stats['median']:,.2f}{u}")


def print_top_blocks(data, field, n=3):
    """Print top N blocks by a given field.

    Args:
        data: List of block metric dicts
        field: Field name to sort by
        n: Number of top blocks to show
    """
    with_field = [d for d in data if d.get(field) is not None]
    if not with_field:
        print(f"  No data for {field}")
        return

    top = sorted(
        with_field,
        key=lambda d: d[field],
        reverse=True,
    )[:n]

    # Determine unit and multiplier
    if field.endswith("_seconds"):
        unit = "ms"
        multiplier = 1000
    else:
        unit = ""
        multiplier = 1

    for d in top:
        val = d[field] * multiplier
        if unit:
            print(f"  block {d['block_number']}: {val:.1f} {unit}")
        else:
            print(f"  block {d['block_number']}: {val:,.0f}")


def print_all_statistics(data):
    """Print comprehensive statistics for block metrics data.

    Args:
        data: List of block metric dicts
    """
    print("\nTop 3 blocks by processing_time:")
    print_top_blocks(data, "processing_time_seconds", 3)

    print("\nTop 3 blocks by execution_time:")
    print_top_blocks(data, "execution_time_seconds", 3)

    print("\nTop 3 blocks by datasource_flush:")
    print_top_blocks(data, "datasource_flush_seconds", 3)

    print("\nStatistics:")
    print_stats(
        "Block generation time",
        [d.get("block_generation_time") for d in data],
        "s",
    )
    print_stats(
        "Block processing time",
        [
            d["processing_time_seconds"] * 1000
            for d in data
            if d["processing_time_seconds"] is not None
        ],
        "ms",
    )
    print_stats(
        "Block execution time",
        [
            d["execution_time_seconds"] * 1000
            for d in data
            if d["execution_time_seconds"] is not None
        ],
        "ms",
    )
    print_stats(
        "Datasource flush time",
        [
            d["datasource_flush_seconds"] * 1000
            for d in data
            if d.get("datasource_flush_seconds") is not None
        ],
        "ms",
    )
    print_stats(
        "Block difficulty",
        [d["difficulty"] for d in data],
    )
    print_stats(
        "Gas used",
        [d["gas_used"] for d in data],
    )


# JSON utilities
def save_json(data, path):
    """Save data to JSON file.

    Args:
        data: Data to save
        path: Output file path
    """
    # Create directory if needed
    dir_path = os.path.dirname(path)
    if dir_path:
        os.makedirs(dir_path, exist_ok=True)

    with open(path, "w") as f:
        json.dump(data, f, indent=2)
    print(f"Saved {len(data)} blocks to {path}")


def load_json(path):
    """Load data from JSON file.

    Args:
        path: Input file path

    Returns:
        Loaded data
    """
    with open(path) as f:
        data = json.load(f)
    print(f"Loaded {len(data)} blocks from {path}")
    return data


# Main function
def main():
    parser = argparse.ArgumentParser(
        description="Block metrics tool for RSKj",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Collect data and save to JSON
  %(prog)s --host node.example.com --from-block 84400 --to-block 84420 \\
    --collect --output-json metrics.json

  # Plot and print stats from existing JSON
  %(prog)s --host node.example.com --from-block 84400 --to-block 84420 \\
    --plot --stats --input-json metrics.json

  # Run all operations (collect + plot + stats) in memory
  %(prog)s --host node.example.com --from-block 84400 --to-block 84420 --all
""",
    )

    # Required arguments
    parser.add_argument(
        "--host", required=True,
        help="Hostname (SSH: ubuntu@<host>, RPC: http://<host>:4444)",
    )
    parser.add_argument(
        "--from-block", required=True, type=int,
        help="First block number (inclusive)",
    )
    parser.add_argument(
        "--to-block", required=True, type=int,
        help="Last block number (inclusive)",
    )

    # Operation modes
    mode_group = parser.add_argument_group("operation modes (at least one required)")
    mode_group.add_argument(
        "--collect", action="store_true",
        help="Collect data from logs and RPC",
    )
    mode_group.add_argument(
        "--plot", action="store_true",
        help="Generate PNG plot",
    )
    mode_group.add_argument(
        "--stats", action="store_true",
        help="Print statistics to stdout",
    )
    mode_group.add_argument(
        "--all", action="store_true",
        help="Run all operations (collect + plot + stats)",
    )

    # Optional arguments
    parser.add_argument(
        "--output-json",
        help="Path to save JSON (required for --collect alone)",
    )
    parser.add_argument(
        "--output-png", default="block_metrics.png",
        help="Path for plot output (default: block_metrics.png)",
    )
    parser.add_argument(
        "--input-json",
        help="Load existing JSON instead of collecting (for --plot/--stats only)",
    )

    args = parser.parse_args()

    # Validate operation modes
    if not (args.collect or args.plot or args.stats or args.all):
        parser.error("At least one operation mode is required: --collect, --plot, --stats, or --all")

    # Validate --collect without --all requires --output-json
    if args.collect and not args.all and not args.output_json:
        parser.error("--output-json is required when using --collect alone")

    # Validate --plot/--stats without --collect/--all requires --input-json
    if (args.plot or args.stats) and not (args.collect or args.all) and not args.input_json:
        parser.error("--input-json is required when using --plot/--stats without --collect or --all")

    # Execute operations
    data = None

    if args.all:
        # Run all operations
        data = collect_block_metrics(args.host, args.from_block, args.to_block)
        if args.output_json:
            save_json(data, args.output_json)
        plot_block_metrics(data, args.output_png)
        print_all_statistics(data)

    elif args.collect:
        # Collect only
        data = collect_block_metrics(args.host, args.from_block, args.to_block)
        save_json(data, args.output_json)

        # If also plotting/stats, continue with collected data
        if args.plot:
            plot_block_metrics(data, args.output_png)
        if args.stats:
            print_all_statistics(data)

    else:
        # Plot and/or stats from existing JSON
        data = load_json(args.input_json)
        if args.plot:
            plot_block_metrics(data, args.output_png)
        if args.stats:
            print_all_statistics(data)


if __name__ == "__main__":
    main()
