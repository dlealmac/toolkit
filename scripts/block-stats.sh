#!/bin/bash
# block-stats.sh - List blocks with transaction count and gas used
# Shows a table of blocks with their stats

# Default values
RPC_URL="http://localhost:4444"
DEFAULT_SAMPLE=20

# Usage
usage() {
  echo "Usage: $0 [OPTIONS]"
  echo ""
  echo "Options:"
  echo "  -r, --rpc URL        RPC endpoint (default: $RPC_URL)"
  echo "  -s, --start BLOCK    Start block number"
  echo "  -e, --end BLOCK      End block number"
  echo "  -n, --blocks NUM     Number of recent blocks to list (default: $DEFAULT_SAMPLE)"
  echo "  -h, --help           Show this help"
  echo ""
  echo "Examples:"
  echo "  $0                                    # Last $DEFAULT_SAMPLE blocks from localhost"
  echo "  $0 -n 50                              # Last 50 blocks"
  echo "  $0 -s 1000 -e 1100                    # Blocks 1000 to 1100"
  echo "  $0 -r https://public-node.rsk.co     # Use mainnet"
  exit 0
}

# Parse arguments
START_BLOCK=""
END_BLOCK=""
SAMPLE_BLOCKS=$DEFAULT_SAMPLE

while [[ $# -gt 0 ]]; do
  case $1 in
    -r|--rpc)
      RPC_URL="$2"
      shift 2
      ;;
    -s|--start)
      START_BLOCK="$2"
      shift 2
      ;;
    -e|--end)
      END_BLOCK="$2"
      shift 2
      ;;
    -n|--blocks)
      SAMPLE_BLOCKS="$2"
      shift 2
      ;;
    -h|--help)
      usage
      ;;
    *)
      echo "Unknown option: $1"
      usage
      ;;
  esac
done

# Convert hex to decimal
hex_to_dec() {
  local hex_val="$1"
  hex_val="${hex_val#0x}"
  if [ -z "$hex_val" ] || [ "$hex_val" = "null" ]; then
    echo "0"
  else
    hex_val=$(echo "$hex_val" | tr '[:lower:]' '[:upper:]')
    echo "obase=10; ibase=16; $hex_val" | bc 2>/dev/null || echo "0"
  fi
}

# Get latest block from network
LATEST_HEX=$(curl -s -X POST -H "Content-Type: application/json" \
  --data '{"jsonrpc":"2.0","method":"eth_blockNumber","params":[],"id":1}' \
  $RPC_URL | jq -r '.result')

LATEST=$(hex_to_dec "$LATEST_HEX")

if [ -z "$LATEST" ] || [ "$LATEST" = "0" ]; then
  echo "Error: Could not fetch latest block number from $RPC_URL"
  exit 1
fi

# Determine block range
if [ -n "$START_BLOCK" ] && [ -n "$END_BLOCK" ]; then
  START=$START_BLOCK
  END=$END_BLOCK
  SAMPLE_BLOCKS=$((END - START + 1))
elif [ -n "$START_BLOCK" ]; then
  START=$START_BLOCK
  END=$LATEST
  SAMPLE_BLOCKS=$((END - START + 1))
elif [ -n "$END_BLOCK" ]; then
  END=$END_BLOCK
  START=$((END - SAMPLE_BLOCKS + 1))
else
  END=$LATEST
  START=$((LATEST - SAMPLE_BLOCKS + 1))
fi

echo ""
echo "╔═══════════════════════════════════════════════════════════════════════════╗"
echo "║                         Block Statistics Report                           ║"
echo "╚═══════════════════════════════════════════════════════════════════════════╝"
echo ""
echo "Network: $RPC_URL"
echo "Block Range: $START to $END ($SAMPLE_BLOCKS blocks)"
echo ""
echo "┌──────────┬──────────────┬────────────────┬────────────────┬─────────────┬────────────┐"
echo "│  Block   │ Transactions │    Gas Used    │   Gas Limit    │ Utilization │ Block Time │"
echo "├──────────┼──────────────┼────────────────┼────────────────┼─────────────┼────────────┤"

# Totals for summary
TOTAL_TXS=0
TOTAL_GAS_USED=0
PREV_TIMESTAMP=0
TOTAL_BLOCK_TIME=0
BLOCK_COUNT_FOR_TIME=0

for ((i=START; i<=END; i++)); do
  BLOCK_HEX=$(printf "0x%x" $i)

  RESULT=$(curl -s -X POST -H "Content-Type: application/json" \
    --data "{\"jsonrpc\":\"2.0\",\"method\":\"eth_getBlockByNumber\",\"params\":[\"$BLOCK_HEX\", false],\"id\":1}" \
    $RPC_URL)

  TX_COUNT=$(echo $RESULT | jq -r '.result.transactions | length')
  GAS_USED_HEX=$(echo $RESULT | jq -r '.result.gasUsed')
  GAS_LIMIT_HEX=$(echo $RESULT | jq -r '.result.gasLimit')
  TIMESTAMP_HEX=$(echo $RESULT | jq -r '.result.timestamp')

  GAS_USED=$(hex_to_dec "$GAS_USED_HEX")
  GAS_LIMIT=$(hex_to_dec "$GAS_LIMIT_HEX")
  TIMESTAMP=$(hex_to_dec "$TIMESTAMP_HEX")

  # Calculate block time (difference from previous block)
  if [ $PREV_TIMESTAMP -eq 0 ]; then
    BLOCK_TIME="-"
  else
    BLOCK_TIME=$((TIMESTAMP - PREV_TIMESTAMP))
    TOTAL_BLOCK_TIME=$((TOTAL_BLOCK_TIME + BLOCK_TIME))
    BLOCK_COUNT_FOR_TIME=$((BLOCK_COUNT_FOR_TIME + 1))
  fi
  PREV_TIMESTAMP=$TIMESTAMP

  # Calculate utilization percentage
  if [ "$GAS_LIMIT" != "0" ] && [ -n "$GAS_LIMIT" ]; then
    UTIL=$(echo "scale=1; $GAS_USED * 100 / $GAS_LIMIT" | bc)
  else
    UTIL="0.0"
  fi

  # Format numbers with commas for readability
  GAS_USED_FMT=$(printf "%'d" $GAS_USED)
  GAS_LIMIT_FMT=$(printf "%'d" $GAS_LIMIT)

  # Format block time
  if [ "$BLOCK_TIME" = "-" ]; then
    BLOCK_TIME_FMT="-"
  else
    BLOCK_TIME_FMT="${BLOCK_TIME}s"
  fi

  printf "│ %8d │ %12d │ %14s │ %14s │ %10s%% │ %10s │\n" "$i" "$TX_COUNT" "$GAS_USED_FMT" "$GAS_LIMIT_FMT" "$UTIL" "$BLOCK_TIME_FMT"

  # Accumulate totals
  TOTAL_TXS=$((TOTAL_TXS + TX_COUNT))
  TOTAL_GAS_USED=$((TOTAL_GAS_USED + GAS_USED))
done

echo "└──────────┴──────────────┴────────────────┴────────────────┴─────────────┴────────────┘"

# Summary
echo ""
echo "┌─────────────────────────────────────────────────────────────────────────┐"
echo "│ SUMMARY                                                                 │"
echo "├─────────────────────────────────────────────────────────────────────────┤"

TOTAL_GAS_FMT=$(printf "%'d" $TOTAL_GAS_USED)
AVG_TXS=$(echo "scale=2; $TOTAL_TXS / $SAMPLE_BLOCKS" | bc)
AVG_GAS=$(echo "scale=0; $TOTAL_GAS_USED / $SAMPLE_BLOCKS" | bc)
AVG_GAS_FMT=$(printf "%'d" $AVG_GAS)

# Calculate average block time
if [ $BLOCK_COUNT_FOR_TIME -gt 0 ]; then
  AVG_BLOCK_TIME=$(echo "scale=2; $TOTAL_BLOCK_TIME / $BLOCK_COUNT_FOR_TIME" | bc)
  AVG_BLOCK_TIME_FMT="${AVG_BLOCK_TIME}s"
else
  AVG_BLOCK_TIME_FMT="N/A"
fi

printf "│ %-35s %35s │\n" "Total Blocks:" "$SAMPLE_BLOCKS"
printf "│ %-35s %35s │\n" "Total Transactions:" "$TOTAL_TXS"
printf "│ %-35s %35s │\n" "Total Gas Used:" "$TOTAL_GAS_FMT"
printf "│ %-35s %35s │\n" "Avg Transactions per Block:" "$AVG_TXS"
printf "│ %-35s %35s │\n" "Avg Gas Used per Block:" "$AVG_GAS_FMT"
printf "│ %-35s %35s │\n" "Avg Block Time:" "$AVG_BLOCK_TIME_FMT"
echo "└─────────────────────────────────────────────────────────────────────────┘"

echo ""
echo "Timestamp: $(date)"

