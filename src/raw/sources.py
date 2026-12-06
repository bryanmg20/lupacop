import os
from dataclasses import dataclass

from dotenv import load_dotenv

load_dotenv()


@dataclass(frozen=True)
class SourceConfig:
    """Configuration for one SECOP II Socrata dataset."""

    name: str
    env_url_var: str
    record_id_col: str
    update_col: str
    signing_col: str

    def get_api_url(self) -> str:
        url = os.getenv(self.env_url_var)
        if not url:
            raise ValueError(f"{self.env_url_var} environment variable is required for source '{self.name}'")
        return url


SOURCES: dict[str, SourceConfig] = {
    "contracts": SourceConfig(
        name="contracts",
        env_url_var="API_SECOPII",
        record_id_col="id_contrato",
        update_col="ultima_actualizacion",
        signing_col="fecha_de_firma",
    ),
}


def get_source(name: str) -> SourceConfig:
    """Return the SourceConfig for a registered SECOP II dataset."""
    if name not in SOURCES:
        raise ValueError(f"Unknown source {name!r}. Available sources: {sorted(SOURCES)}")
    return SOURCES[name]
