"""CI sample: pins a package below what the snowflake integration requires.

snowflake-connector-python needs sortedcontainers>=2.4.0, so on a base with
snowflake the build must fail on `pip check`.
"""
from typing import List


class Connector:
    def fetch_metadata(self, limit: int = 100, offset: int = 0) -> List[dict]:
        return []
