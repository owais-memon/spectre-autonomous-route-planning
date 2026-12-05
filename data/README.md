# Map Caches & Synthetic Cost Dataset Guide

## 1. OpenStreetMap Road Graph Cache (`src/data/cache/`)

- **Source:** OpenStreetMap via `osmnx` (`DataLoader.load_graph_from_place("San Francisco, California, USA", network_type="drive")`).
- **Cached Graph Metrics:** `10,035` nodes and `27,636` directed road edges (`San_Francisco__California__USA_drive.graphml`, excluded from Git via `.gitignore` due to 15+ MB size).
- **Reproduction:** If the cached GraphML file is missing, `DataLoader` automatically fetches and caches the road network on first execution (requires internet access).

---

## 2. Energy & Traversal Cost Dataset (`src/ml_module/cost_predictor.py`)

- **Provenance:** **Synthetically generated** (`CostPredictor.generate_dummy_data(num_samples=1000)`) modeling distance, road elevation gradient, wind speed, and risk weights to an energy/traversal cost target.
- **Note:** Because real flight telemetry logs are not bundled in the public repo, high $R^2$ (`0.9972` test / `0.9954` 5-fold CV) validates fitting fidelity on the synthetic physics generator rather than real-world UAV battery drain.

