"""CI sample: a BI connector whose requirement (tabulate) is in no agent image.

The build must install tabulate into the agent's virtualenv, so this module
imports with the agent's interpreter.
"""
from typing import List

import tabulate


class Connector:
    # The agent calls setup_connection() and close_connection() on every connector; these
    # samples need no client, so both are no-ops.
    def setup_connection(self) -> None:
        pass

    def close_connection(self) -> None:
        pass

    def fetch_metadata(self, limit: int = 100, offset: int = 0) -> List[dict]:
        return [{"name": tabulate.tabulate([["ci-sample"]])}]
