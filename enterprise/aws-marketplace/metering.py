#!/usr/bin/env python3
"""VergeDocs Airgap — Optional AWS Marketplace Metering & Entitlement Module.

Strictly gated behind `AWS_MARKETPLACE_METERING=1` (defaults to OFF).
When disabled, this module performs ZERO imports of `boto3`, ZERO network calls,
and immediately returns a `disabled` status so `--network none` / `egress: []`
air-gapped deployments remain 100% zero-egress.

© 2026 VergeDocs — https://vergedocs.com/airgap/
"""

from __future__ import annotations

import os
import re
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Any, Mapping

ENV_METERING_ENABLED = "AWS_MARKETPLACE_METERING"
ENV_PRODUCT_CODE = "AWS_MARKETPLACE_PRODUCT_CODE"
ENV_USAGE_DIMENSION = "AWS_MARKETPLACE_USAGE_DIMENSION"
ENV_PUBLIC_KEY_VERSION = "AWS_MARKETPLACE_PUBLIC_KEY_VERSION"
ENV_AWS_REGION = "AWS_REGION"

VALID_USAGE_DIMENSIONS: frozenset[str] = frozenset(
    {
        "airgap_core_annual",
        "airgap_regulated_annual",
    }
)

_PRODUCT_CODE_RE = re.compile(r"^[A-Za-z0-9_-]{3,64}$")


class MeteringValidationError(ValueError):
    """Raised when AWS Marketplace ProductCode or UsageDimension is invalid."""


@dataclass(frozen=True)
class MeteringResult:
    """Structured result from an optional AWS Marketplace metering operation."""

    status: str
    enabled: bool
    product_code: str | None = None
    usage_dimension: str | None = None
    quantity: int = 0
    metering_record_id: str | None = None
    public_key_version: int | None = None
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable representation of the metering outcome."""
        return asdict(self)


def is_metering_enabled(environ: Mapping[str, str] | None = None) -> bool:
    """Return True strictly when AWS_MARKETPLACE_METERING is set to '1'."""
    env = os.environ if environ is None else environ
    return str(env.get(ENV_METERING_ENABLED, "")).strip() == "1"


def validate_product_code(product_code: str | None) -> str:
    """Validate AWS Marketplace ProductCode format."""
    if not isinstance(product_code, str) or not product_code.strip():
        raise MeteringValidationError("AWS Marketplace ProductCode must be a non-empty string.")
    cleaned = product_code.strip()
    if not _PRODUCT_CODE_RE.match(cleaned):
        raise MeteringValidationError(
            "AWS Marketplace ProductCode must be 3-64 alphanumeric, underscore, or hyphen characters."
        )
    return cleaned


def validate_usage_dimension(usage_dimension: str | None) -> str:
    """Validate AWS Marketplace UsageDimension against supported Airgap dimensions."""
    if not isinstance(usage_dimension, str) or not usage_dimension.strip():
        raise MeteringValidationError("AWS Marketplace UsageDimension must be a non-empty string.")
    cleaned = usage_dimension.strip()
    if cleaned not in VALID_USAGE_DIMENSIONS:
        allowed = ", ".join(sorted(VALID_USAGE_DIMENSIONS))
        raise MeteringValidationError(
            f"Unsupported AWS Marketplace UsageDimension {cleaned!r}; expected one of: {allowed}."
        )
    return cleaned


class MarketplaceMeteringClient:
    """Opt-in AWS Marketplace Metering client with dependency injection for tests."""

    def __init__(
        self,
        *,
        product_code: str | None = None,
        usage_dimension: str | None = None,
        public_key_version: int | None = None,
        region_name: str | None = None,
        client: Any = None,
        environ: Mapping[str, str] | None = None,
    ) -> None:
        self._env = os.environ if environ is None else environ
        self.enabled = is_metering_enabled(self._env)
        self.product_code = product_code if product_code is not None else self._env.get(ENV_PRODUCT_CODE)
        self.usage_dimension = (
            usage_dimension if usage_dimension is not None else self._env.get(ENV_USAGE_DIMENSION)
        )
        if public_key_version is not None:
            self.public_key_version = int(public_key_version)
        else:
            raw_pkv = str(self._env.get(ENV_PUBLIC_KEY_VERSION, "1")).strip() or "1"
            self.public_key_version = int(raw_pkv)
        self.region_name = (
            region_name
            or self._env.get(ENV_AWS_REGION)
            or self._env.get("AWS_DEFAULT_REGION")
            or None
        )
        self._client = client

    def _get_client(self) -> Any:
        if not self.enabled:
            return None
        if self._client is not None:
            return self._client
        # Lazy import strictly inside the opt-in path so air-gapped deployments
        # never require boto3 or initialize AWS SDK sessions at startup.
        import boto3  # type: ignore[import-not-found]

        self._client = boto3.client("meteringmarketplace", region_name=self.region_name)
        return self._client

    def register_usage(
        self,
        *,
        product_code: str | None = None,
        public_key_version: int | None = None,
        nonce: str | None = None,
    ) -> MeteringResult:
        """Call AWS Marketplace RegisterUsage if enabled; return disabled otherwise."""
        if not self.enabled:
            return MeteringResult(status="disabled", enabled=False)

        validated_code = validate_product_code(product_code if product_code is not None else self.product_code)
        pkv = int(public_key_version if public_key_version is not None else self.public_key_version)
        if pkv < 1:
            raise MeteringValidationError("PublicKeyVersion must be >= 1.")

        try:
            client = self._get_client()
            params: dict[str, Any] = {
                "ProductCode": validated_code,
                "PublicKeyVersion": pkv,
            }
            if nonce:
                params["Nonce"] = nonce
            response = client.register_usage(**params)
            return MeteringResult(
                status="registered",
                enabled=True,
                product_code=validated_code,
                public_key_version=pkv,
                metering_record_id=response.get("Signature") if isinstance(response, dict) else None,
            )
        except Exception as exc:
            return MeteringResult(
                status="error",
                enabled=True,
                product_code=validated_code,
                public_key_version=pkv,
                error=str(exc),
            )

    def meter_usage(
        self,
        *,
        product_code: str | None = None,
        usage_dimension: str | None = None,
        quantity: int = 1,
        timestamp: datetime | None = None,
    ) -> MeteringResult:
        """Call AWS Marketplace MeterUsage if enabled; return disabled otherwise."""
        if not self.enabled:
            return MeteringResult(status="disabled", enabled=False)

        validated_code = validate_product_code(product_code if product_code is not None else self.product_code)
        validated_dim = validate_usage_dimension(
            usage_dimension if usage_dimension is not None else self.usage_dimension
        )
        if not isinstance(quantity, int) or quantity < 0:
            raise MeteringValidationError("UsageQuantity must be a non-negative integer.")

        ts = timestamp or datetime.now(timezone.utc)

        try:
            client = self._get_client()
            response = client.meter_usage(
                ProductCode=validated_code,
                Timestamp=ts,
                UsageDimension=validated_dim,
                UsageQuantity=quantity,
            )
            record_id = response.get("MeteringRecordId") if isinstance(response, dict) else None
            return MeteringResult(
                status="metered",
                enabled=True,
                product_code=validated_code,
                usage_dimension=validated_dim,
                quantity=quantity,
                metering_record_id=record_id,
            )
        except Exception as exc:
            return MeteringResult(
                status="error",
                enabled=True,
                product_code=validated_code,
                usage_dimension=validated_dim,
                quantity=quantity,
                error=str(exc),
            )


def safe_meter_extraction(
    *,
    product_code: str | None = None,
    usage_dimension: str | None = None,
    quantity: int = 1,
    client: Any = None,
    environ: Mapping[str, str] | None = None,
) -> MeteringResult:
    """Non-throwing wrapper for extraction pipelines; never crashes extraction."""
    env = os.environ if environ is None else environ
    if not is_metering_enabled(env):
        return MeteringResult(status="disabled", enabled=False)

    try:
        meter_client = MarketplaceMeteringClient(
            product_code=product_code,
            usage_dimension=usage_dimension,
            client=client,
            environ=env,
        )
        return meter_client.meter_usage(quantity=quantity)
    except Exception as exc:
        return MeteringResult(
            status="error",
            enabled=True,
            product_code=product_code,
            usage_dimension=usage_dimension,
            quantity=quantity,
            error=str(exc),
        )
