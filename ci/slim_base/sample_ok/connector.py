"""CI sample: a BI connector whose requirement (tabulate) is in no agent image.

The build must install tabulate into the agent's virtualenv, so this module
imports with the agent's interpreter.
"""
from typing import List

import tabulate


class Connector:
    def fetch_metadata(self, limit: int = 100, offset: int = 0) -> List[dict]:
        return [{"name": tabulate.tabulate([["ci-sample"]])}]
