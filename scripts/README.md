# Scripts

Utility scripts for blockchain analysis and monitoring.

## Scripts

### rsk-stats.sh

RSK Network Performance Dashboard - Analyzes block and transaction metrics from RSK-compatible networks.

#### Features

- Block timing analysis (average, min/max block times)
- Transaction throughput metrics (TPS, transactions per block)
- Gas utilization statistics
- Transaction type breakdown:
  - Contract deployments
  - Contract calls
  - Simple RBTC transfers
  - REMASC reward transactions
  - Bridge transactions

#### Requirements

- `curl`
- `jq`
- `bc`

#### Usage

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

#### Options

| Option | Description |
|--------|-------------|
| `-r, --rpc URL` | RPC endpoint (default: http://localhost:4444) |
| `-s, --start BLOCK` | Start block number |
| `-e, --end BLOCK` | End block number |
| `-n, --blocks NUM` | Number of recent blocks to sample (default: 100) |
| `-h, --help` | Show help |

---

### block-stats.sh

Block Statistics Report - Lists blocks with transaction count, gas usage, and timing in a formatted table.

#### Features

- Per-block statistics in tabular format
- Transaction count per block
- Gas used vs gas limit with utilization percentage
- Block time calculation (time since previous block)
- Summary with totals and averages

#### Requirements

- `curl`
- `jq`
- `bc`

#### Usage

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

#### Options

| Option | Description |
|--------|-------------|
| `-r, --rpc URL` | RPC endpoint (default: http://localhost:4444) |
| `-s, --start BLOCK` | Start block number |
| `-e, --end BLOCK` | End block number |
| `-n, --blocks NUM` | Number of recent blocks to list (default: 20) |
| `-h, --help` | Show help |

#### Sample Output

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
