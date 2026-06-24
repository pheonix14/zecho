# ◈ XTREME DEPLOYER — RELEASE X7

> **XTREME DEPLOYER X7** · Ultra-Low-Latency Multi-Target Heartbeat Engine  
> Wasmer-Native · Zero-Dependency · P2P Mesh Synchronisation · 1Hz Pulse Emitter

---

## ◎ Overview

**XTREME DEPLOYER X7** is the watchdog and keep-alive engine powering the XTREME platform's deployment infrastructure. Built entirely on Python's standard library with no third-party dependencies, it is designed to run natively on **Wasmer** and compatible containerized WSGI runners.

Its sole mission: ensure that all XTREME nodes, mirror nodes, and telemetry hooks remain permanently awake — bypassing aggressive sleep policies enforced by cloud platforms such as **Render**, **Heroku**, and **Glitch** — through a high-frequency, configurable pulse cycle.

X7 introduces **P2P Gossip Mesh Networking**, enabling multiple deployer instances to automatically discover each other and mutually reinforce keep-alive pulses across the network without manual configuration.

---

## ⬡ Architecture

```
┌──────────────────────────────────────────────────────┐
│               XTREME DEPLOYER X7 ENGINE              │
│                                                      │
│   ┌────────────┐   ┌────────────┐   ┌─────────────┐ │
│   │  PingLoop  │   │ SelfPing   │   │   WSGI App  │ │
│   │  Thread    │   │  Thread    │   │  (Request   │ │
│   │ (1s cycle) │   │ (55s cron) │   │   Handler)  │ │
│   └─────┬──────┘   └─────┬──────┘   └──────┬──────┘ │
│         │                │                 │         │
│   ┌─────▼──────────────────────────────────▼──────┐  │
│   │         GLOBAL WATCHDOG STATE                 │  │
│   │  targets[] · logs[] · p2p_mesh · ping_interval│  │
│   └───────────────────────┬───────────────────────┘  │
│                           │                          │
│   ┌───────────────────────▼───────────────────────┐  │
│   │            targets.json  (Persistent)          │  │
│   └───────────────────────────────────────────────┘  │
└──────────────────────────────────────────────────────┘
```

---

## ◉ Key Features

| Feature | Description |
| :--- | :--- |
| **Multi-Target Pulsing** | Simultaneously manages unlimited keep-alive targets via parallel threads |
| **1Hz Configurable Frequency** | Configurable pulse interval from 1s (max speed) to 120s (low-power mode); default 30s |
| **P2P Gossip Mesh** | Nodes exchange active peer lists via `X-Peers` headers, enabling auto-discovery of new nodes |
| **Self-Ping Watchdog** | Internal 55s cron fires `/api/cron-pulse` to keep the deployer itself alive |
| **Atomic Persistence** | Target list is written atomically to `targets.json` on every state change |
| **Builtin Target Injection** | Core XTREME endpoints are always present after every restart — cannot be accidentally deleted |
| **Zero External Dependencies** | Pure Python: `urllib`, `threading`, `json`, `os` — 100% Wasmer-compatible |
| **Auto Self-URL Detection** | Detects and registers its own public URL on first request from an external host |
| **CORS-Ready WSGI** | Full CORS headers on every response for cross-origin dashboard access |

---

## ◫ Builtin Targets

These targets are hardcoded into the engine and are **always injected** on startup regardless of `targets.json` state:

| Label | URL | Purpose |
| :--- | :--- | :--- |
| `CORE PULSE` | `https://xtreme-f6jh.onrender.com` | XTREME primary node keep-alive |
| `TELEMETRY HOOK` | `https://xtreme-f6jh.onrender.com/hook` | XTREME inbound hook receiver |

---

## ◈ API Specification

The deployer exposes the following **WSGI endpoints** over HTTP:

| Endpoint | Method | Description |
| :--- | :--- | :--- |
| `/` | `GET` | Main real-time dashboard UI |
| `/api/status` | `GET` | Returns full global watchdog state as JSON |
| `/api/cron-pulse` | `GET` | Internal cron heartbeat — streams 15 keepalive bytes then returns `{"status":"ok"}` |
| `/hook` `/api/hook` `/hook.html` | `GET` | Inbound pulse receiver; returns peer list for gossip mesh |
| `/api/add` | `POST` | Register a new target URL with optional label |
| `/api/remove` | `POST` | Decommission a target by URL |
| `/api/toggle` | `POST` | Pause or resume a specific target pulse |
| `/api/set-self-url` | `POST` | Manually configure this node's public self-URL |
| `/api/set-config` | `POST` | Update runtime config (`ping_interval`, `p2p_mesh`) |

### `POST /api/add` — Request Body
```json
{
  "url": "https://your-app.onrender.com",
  "label": "MY NODE"
}
```

### `POST /api/set-config` — Request Body
```json
{
  "ping_interval": 30,
  "p2p_mesh": true
}
```

### `GET /api/status` — Response Shape
```json
{
  "targets": [...],
  "logs": [...],
  "pings_received": 512,
  "start_time": 1716000000.0,
  "uptime": "2h 14m 33s",
  "self_ping_count": 144,
  "self_ping_last": "10:28:01",
  "ping_interval": 30,
  "p2p_mesh": true,
  "self_url": "https://xtreme-deployer.wasmer.app"
}
```

---

## ⬡ P2P Gossip Mesh

When **P2P Heartbeat Mesh** is enabled, every outbound ping carries an `X-Peers` HTTP header containing the list of all currently active target URLs. The receiving node (if also running XTREME DEPLOYER X7) parses these headers and automatically registers any unknown peers as new pulse targets.

This creates a **self-healing decentralized keep-alive mesh** — nodes discover each other dynamically without any central registry.

```
Node A ─── X-Peers: [Node B, Node C] ──▶ Node B
Node B ─── X-Peers: [Node A, Node C] ──▶ Node C
Node C ─── X-Peers: [Node A, Node B] ──▶ Node A
```

---

## ◎ Deployment on Wasmer

XTREME DEPLOYER X7 is optimized for **Wasmer Edge** deployment.

### Prerequisites
- A Wasmer account at [wasmer.io](https://wasmer.io)
- The Wasmer CLI installed: `curl https://get.wasmer.io -sSfL | sh`

### Deploy
```bash
# From the /awake directory:
wasmer deploy
```

> Ensure `wasmer.toml` and `app.yaml` are present in the `/awake` directory.

### Environment Variables

| Variable | Default | Description |
| :--- | :--- | :--- |
| `PORT` | `8080` | HTTP server port |
| `SELF_URL` | auto-detected | This deployer instance's public URL |
| `AWAKE_URL` | alias for SELF_URL | Alternative self-URL env override |
| `AWAKE_TARGETS` | `[]` | JSON array of additional target URLs/objects to inject at startup |

### `AWAKE_TARGETS` Format
```json
[
  "https://my-app.onrender.com",
  {"url": "https://mirror.onrender.com", "label": "MIRROR NODE"}
]
```

---

## ◫ Local Development

```bash
# Run standalone (no Wasmer required)
python awake/main.py
```

The built-in `wsgiref.simple_server` will start on port `8080` (or `$PORT`).

```
[AWAKE] Standalone server starting on port 8080
[AWAKE] Loaded 2 target(s)
[AWAKE] No wasmer.io required — fully self-sustaining
[AWAKE] GUI online → http://localhost:8080
```

---

## ◉ File Structure

```
awake/
├── main.py            ← Core WSGI engine (zero-dependency)
├── wasmer.toml        ← Wasmer package + module configuration
├── app.yaml           ← Wasmer Edge app config + cron job spec
├── targets.json       ← Persistent target state (auto-managed)
└── templates/
    └── index.html     ← Real-time pulse monitor dashboard UI
```

---

## ◈ Release Notes — X7

- **[NEW]** P2P Gossip Mesh via `X-Peers` header propagation
- **[NEW]** Configurable ping interval slider (1s–120s) in dashboard UI
- **[NEW]** Self-URL auto-detection and auto-registration on first public request
- **[NEW]** `POST /api/set-config` runtime config endpoint
- **[NEW]** `POST /api/set-self-url` endpoint for manual self-URL override
- **[IMPROVED]** Atomic `targets.json` writes via `.tmp` swap strategy
- **[IMPROVED]** Parallel ping threads with 3s join timeout per cycle
- **[IMPROVED]** Retry logic on all outbound pings (2 attempts with 1s backoff)
- **[IMPROVED]** Internal self-ping watchdog loop independent of Wasmer cron
- **[IMPROVED]** BUILTIN_TARGETS merge strategy — builtins always survive restarts

---

## ◫ License

**Closed Source · Proprietary Software**  
© 2026 XTREME CORE. All rights reserved.

Unauthorized distribution, copying, modification, or commercial use is strictly prohibited.

---

<div align="center">

*Powered by **XTREME DEPLOYER X7** · Built for Permanence*

</div>
