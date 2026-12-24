from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator

Identifier = Annotated[str, Field(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_-]{0,62}$")]
Credential = Annotated[str, Field(min_length=32, max_length=128)]


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Policy(Contract):
    automatic_import: bool = True
    poll_seconds: int = Field(default=30, ge=5, le=3600)
    min_free_mib: int = Field(default=256, ge=32, le=1_000_000)
    max_asset_mib: int = Field(default=16384, ge=1, le=1_000_000)
    extensions: list[str] = Field(
        default_factory=lambda: [
            "jpg",
            "jpeg",
            "nef",
            "cr2",
            "cr3",
            "arw",
            "dng",
            "png",
            "heic",
            "mp4",
            "mov",
        ],
        max_length=64,
    )

    @field_validator("extensions")
    @classmethod
    def validate_extensions(cls, values):
        if any(
            not value.isascii() or not value.isalnum() or len(value) > 12
            for value in values
        ):
            raise ValueError("extensions must be ASCII alphanumeric")
        return [value.lower() for value in values]


class Destination(Contract):
    id: Identifier
    kind: Literal["opencloud", "webdav", "immich", "s3"]
    url: str = Field(max_length=1024)
    username: str = Field(default="", max_length=256)
    secret: SecretStr
    mode: Literal["PUSH_ONLY", "PUSH_WITH_VERIFICATION"] = "PUSH_WITH_VERIFICATION"
    bucket: str = Field(default="", max_length=63)
    region: str = Field(default="us-east-1", pattern=r"^[a-z0-9-]{1,32}$")
    timeout_seconds: int = Field(default=90, ge=5, le=900)


class Rule(Contract):
    destination: Identifier
    extensions: list[str] = Field(default_factory=list, max_length=64)
    sources: list[Identifier] = Field(default_factory=list, max_length=64)
    path: str = Field(
        default="{year}/{month}/{checksum}/{original_filename}", max_length=512
    )
    priority: int = Field(default=0, ge=-100, le=100)


class EdgeConfig(Contract):
    version: Literal[1] = 1
    policy: Policy = Field(default_factory=Policy)
    destinations: list[Destination] = Field(default_factory=list, max_length=32)
    rules: list[Rule] = Field(default_factory=list, max_length=100)
    enable_ptp: bool = False


class PairRequest(Contract):
    device_id: Identifier
    name: str = Field(min_length=1, max_length=64)
    proof: Credential


class Telemetry(Contract):
    protocol: Literal[1] = 1
    version: str = Field(max_length=32)
    revision: int = Field(ge=0)
    local_changes: bool = False
    policy: Policy
    queue: int = Field(ge=0, le=1_000_000_000)
    cameras: int = Field(ge=0, le=1000)
    free_bytes: int = Field(ge=0)
