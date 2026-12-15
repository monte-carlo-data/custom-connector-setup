"""CI sample: imports a driver that only an agent image with Databricks ships.

requirements.txt does not list it, so on a slim base without the databricks
integration the build must fail on the import check.
"""
from typing import List

import databricks.sql  # noqa: F401


class Connector:
    # The agent calls setup_connection() and close_connection() on every connector; these
    # samples need no client, so both are no-ops.
    def setup_connection(self) -> None:
        pass

    def close_connection(self) -> None:
        pass

    def fetch_metadata(self, limit: int = 100, offset: int = 0) -> List[dict]:
        return []
