"""A tiny Prometheus exporter: request counts and one latency histogram, kept in memory."""
import threading
from collections import Counter

BUCKETS = [0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5]  # seconds


class Metrics:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.requests: Counter = Counter()      # (method, route, status) -> count
        self.bucket_counts = [0] * len(BUCKETS)  # requests that took <= each bucket
        self.duration_sum = 0.0
        self.duration_count = 0

    def observe(self, method: str, route: str, status: int, seconds: float) -> None:
        with self.lock:
            self.requests[(method, route, status)] += 1
            self.duration_sum += seconds
            self.duration_count += 1
            for i, bound in enumerate(BUCKETS):
                if seconds <= bound:
                    self.bucket_counts[i] += 1

    def render(self, gauges: dict[str, float]) -> str:
        """Return everything in the Prometheus text format. `gauges` are extra name -> value pairs."""
        lines = ["# HELP http_requests_total Requests handled, by method, route and status.",
                 "# TYPE http_requests_total counter"]
        with self.lock:
            for (method, route, status), count in sorted(self.requests.items()):
                lines.append(f'http_requests_total{{method="{method}",route="{route}",status="{status}"}} {count}')
            lines += ["# HELP http_request_duration_seconds Time spent handling a request.",
                      "# TYPE http_request_duration_seconds histogram"]
            for bound, count in zip(BUCKETS, self.bucket_counts):
                lines.append(f'http_request_duration_seconds_bucket{{le="{bound}"}} {count}')
            lines.append(f'http_request_duration_seconds_bucket{{le="+Inf"}} {self.duration_count}')
            lines.append(f"http_request_duration_seconds_sum {self.duration_sum:.6f}")
            lines.append(f"http_request_duration_seconds_count {self.duration_count}")
        for name, value in gauges.items():
            lines += [f"# TYPE {name} gauge", f"{name} {value}"]
        return "\n".join(lines) + "\n"
