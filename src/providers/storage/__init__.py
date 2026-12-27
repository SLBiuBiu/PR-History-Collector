from dataclasses import dataclass

from collector.config import Config, providers_from_env, storage_options
from core.storage import ObjectStore


@dataclass(frozen=True)
class StorageConfig:
    storage_provider: str
    data_dir: str
    s3_endpoint_url: str | None
    s3_bucket: str
    aws_region: str

    @classmethod
    def from_env(cls) -> "StorageConfig":
        storage, _ = providers_from_env()
        return cls(**storage_options(storage))


def aws_client(service: str, region: str, **kwargs):
    import boto3
    from botocore.config import Config as SDKConfig

    # Only the explicit, validated S3 endpoint may redirect collector traffic.
    config = SDKConfig(ignore_configured_endpoint_urls=True)
    return boto3.client(service, region_name=region, config=config, **kwargs)


def make_store(cfg: Config | StorageConfig) -> ObjectStore:
    if cfg.storage_provider == "filesystem":
        from providers.storage.filesystem import FileStore

        return FileStore(cfg.data_dir)

    from providers.storage.s3 import S3Store

    client = aws_client("s3", cfg.aws_region, endpoint_url=cfg.s3_endpoint_url)
    return S3Store(cfg.s3_bucket, client)
