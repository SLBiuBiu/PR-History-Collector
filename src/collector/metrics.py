from __future__ import annotations


def emit(cw_client, namespace: str, name: str, value: float, unit: str = "Count") -> None:
    cw_client.put_metric_data(
        Namespace=namespace,
        MetricData=[{"MetricName": name, "Value": value, "Unit": unit}],
    )


def emit_many(cw_client, namespace: str, data: list[tuple[str, float, str]]) -> None:
    cw_client.put_metric_data(
        Namespace=namespace,
        MetricData=[{"MetricName": name, "Value": value, "Unit": unit} for name, value, unit in data],
    )
