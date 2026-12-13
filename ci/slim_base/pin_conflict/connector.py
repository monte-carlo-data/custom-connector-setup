"""CI sample: pins a package the agent image ships to another version.

The connector installs are constrained to the agent venv's versions, so on a
base with snowflake (which brings sortedcontainers 2.4.0) the build must fail
on the install instead of downgrading the agent's copy.
"""
from typing import List


class Connector:
    def fetch_metadata(self, limit: int = 100, offset: int = 0) -> List[dict]:
        return []
