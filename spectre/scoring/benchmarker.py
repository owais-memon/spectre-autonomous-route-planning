import time
import httpx
import asyncio
import numpy as np
from typing import Dict, Any, List

class Benchmarker:
    async def benchmark(self, url: str, requests: int = 10) -> Dict[str, Any]:
        """
        Runs a series of requests against the target URL and returns latency statistics.
        """
        latencies = []
        
        async with httpx.AsyncClient() as client:
            for _ in range(requests):
                start = time.perf_counter()
                try:
                    await client.get(url)
                    latencies.append((time.perf_counter() - start) * 1000) # ms
                except Exception:
                    # If request fails, we might want to log it or skip
                    pass

        if not latencies:
            return {
                "latency_p50": 0,
                "latency_p95": 0,
                "latency_p99": 0,
                "requests_failed": requests
            }

        return {
            "latency_p50": np.percentile(latencies, 50),
            "latency_p95": np.percentile(latencies, 95),
            "latency_p99": np.percentile(latencies, 99),
            "requests_failed": requests - len(latencies)
        }
