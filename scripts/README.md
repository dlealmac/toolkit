# Scripts

Utility scripts for blockchain analysis and monitoring.


## rsk-stats.sh

RSK Network Performance Dashboard - Analyzes block and transaction metrics from RSK-compatible networks.

### Features

- Block timing analysis (average, min/max block times)
- Transaction throughput metrics (TPS, transactions per block)
- Gas utilization statistics
- Transaction type breakdown:
  - Contract deployments
  - Contract calls
  - Simple RBTC transfers
  - REMASC reward transactions
  - Bridge transactions

### Requirements

- `curl`
- `jq`
- `bc`

### Usage

```bash
# Analyze last 100 blocks from localhost
./rsk-stats.sh

# Analyze last 50 blocks
./rsk-stats.sh -n 50

# Analyze specific block range
./rsk-stats.sh -s 1000 -e 1100

# Use RSK mainnet
./rsk-stats.sh -r https://public-node.rsk.co

# Use RSK testnet
./rsk-stats.sh -r https://public-node.testnet.rsk.co
```

### Options

| Option | Description |
|--------|-------------|
| `-r, --rpc URL` | RPC endpoint (default: http://localhost:4444) |
| `-s, --start BLOCK` | Start block number |
| `-e, --end BLOCK` | End block number |
| `-n, --blocks NUM` | Number of recent blocks to sample (default: 100) |
| `-h, --help` | Show help |

---

## block-stats.sh

Block Statistics Report - Lists blocks with transaction count, gas usage, and timing in a formatted table.

### Features

- Per-block statistics in tabular format
- Transaction count per block
- Gas used vs gas limit with utilization percentage
- Block time calculation (time since previous block)
- Summary with totals and averages

### Requirements

- `curl`
- `jq`
- `bc`

### Usage

```bash
# List last 20 blocks from localhost
./block-stats.sh

# List last 50 blocks
./block-stats.sh -n 50

# List specific block range
./block-stats.sh -s 1000 -e 1100

# Use RSK mainnet
./block-stats.sh -r https://public-node.rsk.co
```

### Options

| Option | Description |
|--------|-------------|
| `-r, --rpc URL` | RPC endpoint (default: http://localhost:4444) |
| `-s, --start BLOCK` | Start block number |
| `-e, --end BLOCK` | End block number |
| `-n, --blocks NUM` | Number of recent blocks to list (default: 20) |
| `-h, --help` | Show help |

### Sample Output

```
╔═══════════════════════════════════════════════════════════════════════════╗
║                         Block Statistics Report                           ║
╚═══════════════════════════════════════════════════════════════════════════╝

┌──────────┬──────────────┬────────────────┬────────────────┬─────────────┬────────────┐
│  Block   │ Transactions │    Gas Used    │   Gas Limit    │ Utilization │ Block Time │
├──────────┼──────────────┼────────────────┼────────────────┼─────────────┼────────────┤
│   1000   │            5 │        210,000 │     6,800,000  │        3.0% │         -  │
│   1001   │           12 │        504,000 │     6,800,000  │        7.4% │        30s │
└──────────┴──────────────┴────────────────┴────────────────┴─────────────┴────────────┘
```

## block_metrics.py

Collects and visualizes per-block metrics from RSKj nodes by combining RPC data with log parsing.

### Usage

```bash
python3 block_metrics.py --host <hostname> --from-block N --to-block M [options]
```

### Operation Modes

At least one mode is required:

| Flag | Description |
|------|-------------|
| `--collect` | Fetch data from logs (SSH) and RPC, save to JSON |
| `--plot` | Generate PNG plot from data |
| `--stats` | Print statistics to stdout |
| `--all` | Run all operations (collect + plot + stats) |

### Examples

```bash
# Collect data and save to JSON
python3 block_metrics.py --host node-use1-1.betanet.rskcomputing.net \
  --from-block 84400 --to-block 84420 --collect --output-json metrics.json

# Plot and stats from existing JSON
python3 block_metrics.py --host node-use1-1.betanet.rskcomputing.net \
  --from-block 84400 --to-block 84420 --plot --stats --input-json metrics.json

# All-in-one (collect + plot + stats, no intermediate JSON)
python3 block_metrics.py --host node-use1-1.betanet.rskcomputing.net \
  --from-block 84400 --to-block 84420 --all
```

### Assumptions

- **SSH**: Connects as `ubuntu@<hostname>`. Logs are at `/var/log/rsk/rsk.log` (and rotated `.gz` files).
- **RPC**: Endpoint at `http://<hostname>:4444`.

### JSON Output (`--output-json`)

Array of block objects with fields:

| Field | Description |
|-------|-------------|
| `block_number` | Block height |
| `block_hash` | Block hash |
| `timestamp` | Unix timestamp |
| `gas_limit`, `gas_used` | Gas metrics |
| `difficulty`, `total_difficulty` | Mining difficulty |
| `tx_count`, `uncle_count` | Transaction and uncle counts |
| `block_generation_time` | Seconds since previous block |
| `processing_time_seconds` | Total block processing time (from logs) |
| `execution_time_seconds` | Transaction execution time (from logs) |
| `datasource_flush_seconds` | Database flush time (from logs) |

### Plot (`--output-png`, default: `block_metrics.png`)

5-panel stacked chart showing:
1. Gas limit vs gas used
2. Difficulty
3. Block generation time
4. Processing/execution/flush times
5. Uncle count

### Statistics (`--stats`)

Prints to stdout:
- Top 3 blocks by processing, execution, and flush time
- Min/max/avg/median for generation time, processing time, execution time, flush time, difficulty, and gas used
