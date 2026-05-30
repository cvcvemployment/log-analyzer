# Log Analysis Automation with Local LLM

Automated log monitoring system using local LLM (Ollama) with Telegram alerts.

## Stack
- **Python 3.12** — log agent
- **Ollama + llama3.2:3b** — local LLM, no cloud, no API costs
- **Docker Compose** — containerized deployment
- **SQLite** — alert history and statistics
- **Telegram Bot** — real-time alerts and daily reports

## Architecture
Ubuntu Server → Python Agent → Ollama (LLM) → Telegram Bot
↓
SQLite DB

## Features
- Reads `/var/log/syslog` every 60 seconds
- Filters and deduplicates error lines
- Analyzes errors with local LLM (no data leaves the server)
- Sends alerts to Telegram with severity: LOW/MEDIUM/HIGH
- Daily report at 9:00 with 24h statistics
- Saves all alerts to SQLite for pattern analysis

## Quick Start

```bash
git clone https://github.com/YOUR_USERNAME/log-analyzer
cd log-analyzer
cp docker-compose.example.yml docker-compose.yml
# Edit docker-compose.yml — add your TELEGRAM_TOKEN and TELEGRAM_CHAT_ID
docker compose up -d --build
```

## Why Local LLM?
- Zero API costs
- Data never leaves your server
- Works without internet (except Telegram notifications)
- Full control over the model

## Hardware
Tested on: Intel i3-7100, 16GB RAM, Ubuntu 26.04
Model: llama3.2:3b (CPU-only mode)
Average analysis time: 13-30 seconds per request
