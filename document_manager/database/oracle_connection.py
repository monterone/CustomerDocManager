"""Independent Oracle connection for the optional document export workflow."""

import os

import oracledb
from dotenv import load_dotenv

from document_manager.paths import PROJECT_ROOT


def get_oracle_connection():
    load_dotenv(PROJECT_ROOT / ".env")
    settings = {
        "user": os.getenv("ORACLE_USER"),
        "password": os.getenv("ORACLE_PASSWORD"),
        "dsn": os.getenv("ORACLE_DSN"),
    }
    missing = [
        name for name in ("ORACLE_USER", "ORACLE_PASSWORD", "ORACLE_DSN")
        if not os.getenv(name)
    ]
    if missing:
        raise ValueError("Missing Oracle settings: " + ", ".join(missing))

    config_dir = os.getenv("ORACLE_CONFIG_DIR", "").strip()
    if config_dir:
        settings["config_dir"] = config_dir

    return oracledb.connect(**settings)
