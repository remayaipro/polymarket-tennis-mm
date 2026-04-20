# Polymarket Tennis Market-Making Bot

Delta-neutral market-making bot for tennis (ATP + WTA) on Polymarket.

## Features

- **Delta-Neutral Trading**: Net delta < 0.05 at all times
- **Real-Time WebSocket**: CLOB + Sports WS for live match status
- **Risk Management**: Circuit breakers, max position, daily loss limits
- **Rebate Capture**: 0% maker fee + 25% rebate spread
- **Backtestable**: Historical data replay framework
- **Monitored**: Telegram/Discord alerts

## Quick Start

```bash
# Install dependencies
pip install py-clob-client-v2

# Configure
cp .env.example .env
# Add your keys: PRIVATE_KEY, ADDRESS, PROXY (optional)

# Run
python main.py
```

## Architecture

```
main.py
├── TennisMarketDiscovery     # Find tennis markets
├── FairValueEngine          # Probability model
├── OrderBookManager         # CLOB WebSocket
├── InventoryTracker         # Track positions + delta
├── RiskManager             # Circuit breakers
├── QuoteEngine             # Two-sided quotes
├── Rebalancer              # Flatten exposure
└── Logger + AlertManager   # Monitoring
```

## Documentation

- [Polymarket Docs](https://docs.polymarket.com/)
- [Market Maker Guide](https://docs.polymarket.com/market-makers/overview)
- [CLOB V2 Spec](https://docs.polymarket.com/v2-migration)
