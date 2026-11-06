"""OpenMetrics rendering for bounded, process-local gateway telemetry."""

from __future__ import annotations

from collections.abc import Iterator
from typing import cast

from prometheus_client import CollectorRegistry
from prometheus_client.core import CounterMetricFamily, GaugeMetricFamily, Metric
from prometheus_client.openmetrics.exposition import CONTENT_TYPE_LATEST, generate_latest

from omnisense_gateway.dashboard import DashboardCounters, LatencySummary

OPENMETRICS_MEDIA_TYPE = CONTENT_TYPE_LATEST


class _GatewayCollector:
    def __init__(self, counters: DashboardCounters, latency: LatencySummary) -> None:
        self.counters = counters
        self.latency = latency

    def collect(self) -> Iterator[Metric]:
        yield GaugeMetricFamily(
            "osip_gateway_models_registered",
            "Model capabilities currently registered with the gateway.",
            value=self.counters.models_registered,
        )
        yield GaugeMetricFamily(
            "osip_gateway_model_plugins_registered",
            "Model plug-in manifests currently registered with the gateway.",
            value=self.counters.model_plugins_registered,
        )
        yield CounterMetricFamily(
            "osip_gateway_percepts_ingested",
            "Percept packets that completed gateway processing.",
            value=self.counters.percepts_ingested,
        )
        yield CounterMetricFamily(
            "osip_gateway_contexts_emitted",
            "Context updates from completed gateway processing.",
            value=self.counters.contexts_emitted,
        )
        yield CounterMetricFamily(
            "osip_gateway_action_proposals_emitted",
            "Action proposals from completed gateway processing.",
            value=self.counters.action_proposals_emitted,
        )
        yield GaugeMetricFamily(
            "osip_gateway_recent_percept_latency_samples",
            "Number of percepts in the bounded latency window.",
            value=self.latency.count,
        )
        for statistic, value_ms in (
            ("min", self.latency.min_ms),
            ("max", self.latency.max_ms),
            ("avg", self.latency.avg_ms),
        ):
            if value_ms is not None:
                yield GaugeMetricFamily(
                    f"osip_gateway_recent_percept_latency_{statistic}_seconds",
                    f"Reported percept latency ({statistic}) in the recent window.",
                    value=value_ms / 1000,
                    unit="seconds",
                )


def render_openmetrics(counters: DashboardCounters, latency: LatencySummary) -> bytes:
    registry = CollectorRegistry()
    registry.register(_GatewayCollector(counters, latency))
    return cast(bytes, generate_latest(registry))  # type: ignore[no-untyped-call]
