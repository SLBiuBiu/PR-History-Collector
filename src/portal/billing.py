"""Optional account-wide monthly costs. Never fetch as part of automatic refresh."""

import math
import os
from datetime import UTC, datetime, timedelta
from threading import Lock
from time import monotonic

from fastapi import Depends, HTTPException, Query

from providers.storage import aws_client
from .auth import admin


def enabled():
    return os.getenv("PORTAL_ACCOUNT_COSTS") == "true"


def monthly(months):
    today = datetime.now(UTC).date()
    year, month = divmod(today.year * 12 + today.month - months, 12)
    client = aws_client("ce", "us-east-1")
    names = os.getenv("PORTAL_COST_SERVICES", "Amazon Bedrock")
    params = dict(
        TimePeriod={"Start": f"{year:04}-{month + 1:02}-01", "End": (today + timedelta(days=1)).isoformat()},
        Granularity="MONTHLY",
        Metrics=["UnblendedCost"],
        GroupBy=[{"Type": "DIMENSION", "Key": "SERVICE"}],
        Filter={"Dimensions": {"Key": "SERVICE", "Values": [s.strip() for s in names.split(",") if s.strip()]}},
    )
    rows = []
    for _ in range(20):
        page = client.get_cost_and_usage(**params)
        for period in page["ResultsByTime"]:
            for group in period["Groups"]:
                cost = group["Metrics"]["UnblendedCost"]
                amount = float(cost["Amount"])
                if cost["Unit"] != "USD" or not math.isfinite(amount):
                    raise ValueError("Unexpected cost")
                rows.append(dict(month=period["TimePeriod"]["Start"][:7], service=group["Keys"][0], usd=amount))
        if not page.get("NextPageToken"):
            return rows
        params["NextPageToken"] = page["NextPageToken"]
    raise ValueError("Too many billing pages")


def register(app):
    cache = {}
    lock = Lock()

    @app.get("/api/account-costs", dependencies=[Depends(admin)])
    def costs(months: int = Query(3, ge=1, le=12)):
        if not enabled():
            raise HTTPException(404, "Account reporting disabled")
        with lock:
            if months not in cache or monotonic() >= cache[months][0]:
                try:
                    rows = monthly(months)
                except Exception:
                    raise HTTPException(503, "Check Cost Explorer configuration and permissions") from None
                cache[months] = monotonic() + 21600, rows
            return cache[months][1]
