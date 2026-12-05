# Spectre — Autonomous Route Planning, Dynamic Risk Modeling & Multi-Agent Architecture

[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![Python 3.10](https://img.shields.io/badge/Python-3.10-blue.svg)]()
[![FastAPI](https://img.shields.io/badge/FastAPI-Multi--Agent-009688.svg)]()
[![PyMAVLink](https://img.shields.io/badge/MAVLink-ArduPilot%20Ready-orange.svg)]()

A dual-architecture autonomous navigation and multi-agent engineering platform that combines **(1) dynamic risk-aware UAV/UGV path planning over OpenStreetMap graphs with MAVLink mission synthesis (`src/`)**, and **(2) an autonomous Master–Slave–Verifier–Scoring–Improvement microservice mesh (`spectre/`)** for automated task execution, code quality scoring, and remediation.

---

## System Architecture

```text
┌──────────────────────────────────────────────────────────────────────────────┐
│  1. AUTONOMOUS ROUTE PLANNING & MAVLINK ENGINE (src/)                        │
│                                                                              │
│  [OSMnx Graph Loader] ──► [DynamicRiskEngine (NFZ + Highway Risk Weights)]   │
│         │                                │                                   │
│         ▼                                ▼                                   │
│  [CostPredictor RF] ──────────► [A* / Dijkstra Replanner]                    │
│                                          │                                   │
│                                          ▼                                   │
│                         [WaypointConverter -> MAVLink MISSION_ITEM_INT]      │
│                         [MAVLink / Failsafe / GCS Bridge -> SITL / ArduPilot]│
└──────────────────────────────────────────────────────────────────────────────┘

┌──────────────────────────────────────────────────────────────────────────────┐
│  2. MULTI-AGENT CI/CD & SELF-IMPROVEMENT MESH (spectre/)                     │
│                                                                              │
│  [Master Agent :8000] ──► [Slave Worker (TestHarness + Lint + Branch Sim)]   │
│         ▲                                │ artifact + results                │
│         │                                ▼                                   │
│  [Improvement Agent :8003] ◄── [Scoring Agent :8002] ◄── [Verifier :8001]    │
│    (remediation tasks)           (LOC/CC/MI/latency)      (HMAC merge token) │
└──────────────────────────────────────────────────────────────────────────────┘
```

---

## Verified Benchmark & Test Results

### 1. Route Planning, Dynamic Risk & ML Benchmarks ([`scripts/benchmark_system.py`](scripts/benchmark_system.py))
Measured on cached OpenStreetMap road network (`San Francisco, California, USA`, `10,035` nodes, `27,636` edges) via [`reports/benchmark_results.json`](reports/benchmark_results.json):

| Benchmark Component | Configuration / Protocol | Verified Result |
| :--- | :--- | :--- |
| **Graph Hydration (`DataLoader`)** | Cached OSMnx `.graphml` (`10,035` nodes, `27,636` edges) | **`3.52 s`** load time |
| **Baseline `A*` Risk-Weighted Path** | `DynamicRiskEngine` highway weights (`cost_per_unit=1.0`, `risk_w=10.0`) | `133` nodes, cost **`154,193.30`**, **`80.60 ms`** |
| **Baseline `Dijkstra` Path** | Exact shortest-path parity verification on same OD pair | `133` nodes, cost **`154,193.30`**, **`76.62 ms`** |
| **Dynamic No-Fly Zone Replanning** | `250 m` radius obstacle (`100×` risk) injected on path midpoint | Detoured to `114` nodes, cost `154,653.88`, **`82.51 ms`** |
| **MAVLink Mission Generation** | `WaypointConverter(default_alt_m=30.0)` | **`23`** `MISSION_ITEM_INT` items (`Home` + `DO_CHANGE_SPEED` + 20 WPs + `RTL`) |
| **`CostPredictor` (`RandomForestRegressor`)** | 80/20 split + 5-Fold CV (`n=1,000` synthetic physics samples) | Test $R^2$ **`0.9972`** \| CV $R^2$ **`0.9954`** \| MAE `36.42` \| RMSE `58.42` |

### 2. Multi-Agent & Automated Test Verification
- **`pytest tests/ --ignore=tests/test_e2e_flow.py --ignore=tests/test_e2e_workflow.py --ignore=tests/test_sitl_pipeline.py -v`**: **`26 passed`** (covers MAVLink connection & mission protocol, failsafe heartbeat, GCS bridge, Master API SQLite persistence, A*/Dijkstra planning, telemetry risk scaling, Slave harness, Verifier lint/merge tokens, and WaypointConverter).
- **`python tests/test_e2e_workflow.py`**: **`ALL E2E TESTS PASSED`** (validates Slave -> Verifier -> Static Analyzer `LOC=3, CC_avg=1.00, MI_avg=100.00` -> Improvement Agent remediation task flow).
- **`python scripts/run_local_e2e.py --timeout 90`**: **`E2E PASS — final task status: verified_merged`** (boots Master `:8000`, Verifier `:8001`, Scoring `:8002`, Improvement `:8003`, executes full `FileSlaveAgent` task lifecycle without Docker, Scoring Agent returned score `67`).

---

## Methodological Disclosures & Limitations
- **Synthetic Physics Target (`CostPredictor`):** Energy/traversal cost models train on synthetic physics approximations (`CostPredictor.generate_dummy_data(num_samples=1000)`) rather than empirical UAV flight logs. See [data/README.md](data/README.md).
- **Simulated Hardware & Broker Fallbacks:** `tests/test_sitl_pipeline.py` requires an active ArduPilot SITL TCP socket; without SITL or RabbitMQ, the local E2E harness uses simulated MAVLink/telemetry streams and file-based Git/registry fallbacks.
- **Map Scope:** Default cached road graph covers San Francisco (`drive` network); alternate regions download via `osmnx` over network on first run.

---

## Repository Structure

```text
├── src/
│   ├── main.py                   # Autonomous route planning & dynamic obstacle demo entrypoint
│   ├── map_engine/               # OSMnx road graph DataLoader & ObstacleGenerator
│   ├── risk_engine/              # DynamicRiskEngine (geofenced risk multipliers & telemetry scaling)
│   ├── planning/                 # A*, Dijkstra, and RealTimeRePlanner
│   ├── ml_module/                # RandomForest CostPredictor
│   ├── waypoint_converter/       # Path -> PyMAVLink MISSION_ITEM_INT & geofence exporter
│   ├── mavlink_bridge/           # Async MAVLink connection, mission protocol, telemetry listener
│   ├── gcs_bridge/               # Ground Control Station & failsafe bridge
│   └── simulation/               # Headless SITL simulation helpers
├── spectre/
│   ├── common/                   # Shared logging, schemas & broker/storage helpers
│   ├── master/                   # Master Orchestrator FastAPI service (:8000) + SQLite store
│   ├── slave/                    # FileSlaveAgent worker & automated TestHarness (lint/pytest/cov)
│   ├── verifier/                 # Verifier FastAPI service (:8001) with HMAC merge-token signing
│   ├── scoring/                  # Code quality & latency Scoring service (:8002)
│   └── improvement/              # Remediation task generator (:8003)
├── scripts/
│   ├── benchmark_system.py       # Reproducible route planning, replanning & ML benchmark runner
│   └── run_local_e2e.py          # Full 4-service local E2E lifecycle runner (no Docker required)
├── tests/                        # Unit, integration & E2E verification suite
├── reports/
│   └── benchmark_results.json    # Measured graph, replanning, MAVLink & CostPredictor metrics
├── data/
│   └── README.md                 # OSMnx cache & synthetic cost-model documentation
├── docker-compose.yml            # RabbitMQ + 4 FastAPI/worker microservices
├── Dockerfile                    # Container image definition
├── LICENSE                       # MIT License
└── requirements.txt              # Python dependencies
```

---

## Quick Start & Reproduction

### 1. Environment Setup
```bash
python -m venv venv
.\venv\Scripts\activate      # Windows PowerShell
# source venv/bin/activate   # Linux / macOS
pip install -r requirements.txt
```

### 2. Run Route Planning & Dynamic Risk Benchmarks
```bash
python scripts/benchmark_system.py
```

### 3. Run Local 4-Service Multi-Agent E2E Pipeline (No Docker Needed)
```bash
python scripts/run_local_e2e.py --timeout 90
```

### 4. Run Automated Test Suite
```bash
pytest tests/ --ignore=tests/test_e2e_flow.py --ignore=tests/test_e2e_workflow.py --ignore=tests/test_sitl_pipeline.py -v
python tests/test_e2e_workflow.py
```

### 5. Optional: Full Containerized Multi-Agent Mesh
```bash
docker-compose up --build
```
- **Master API:** `http://localhost:8000/docs`
- **Verifier API:** `http://localhost:8001/docs`
- **Scoring API:** `http://localhost:8002/docs`
- **Improvement API:** `http://localhost:8003/docs`

---

## License
Licensed under the **MIT License** — see [LICENSE](LICENSE).
