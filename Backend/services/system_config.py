from __future__ import annotations

from dataclasses import asdict, dataclass


@dataclass(frozen=True, slots=True)
class SystemConfig:
    id: int
    system_name: str
    subsystem_name: str
    connection_type: str
    host: str | None
    port: int
    url: str | None
    local_path: str | None
    namespace: str | None
    username: str | None
    password: str | None
    token: str | None
    command: str | None
    parser_type: str | None
    script_path: str | None
    description: str | None
    manual_version: str | None
    ssl_verify: bool
    selected_pods: tuple[str, ...] | None

    def to_dict(self) -> dict:
        return asdict(self)
