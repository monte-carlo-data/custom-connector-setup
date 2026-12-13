"""CI sample: imports a driver that only an agent image with Databricks ships.

requirements.txt does not list it, so on a slim base without the databricks
integration the build must fail on the import check.
"""
from typing import List

import databricks.sql  # noqa: F401


class Connector:
    def fetch_metadata(self, limit: int = 100, offset: int = 0) -> List[dict]:
        return []
