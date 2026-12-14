from dataclasses import dataclass, field, asdict


@dataclass
class Camera:
    """Contrato de datos común a todas las fuentes (ver AGENTS.md)."""

    id: str
    name: str
    lat: float
    lon: float
    source: str
    image_url: str | None = None
    stream_url: str | None = None
    rehost: bool = False
    altitude: float | None = None
    extra: dict = field(default_factory=dict)

    def is_valid(self) -> bool:
        return (
            bool(self.id)
            and -90 <= self.lat <= 90
            and -180 <= self.lon <= 180
            and not (self.lat == 0 and self.lon == 0)
        )

    def to_dict(self) -> dict:
        return asdict(self)
