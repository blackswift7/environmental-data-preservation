"""Official facts about the data source."""

import tomllib
from functools import cache
from pathlib import Path


@cache
def dwd_kl():
    """Return the facts about the DWD daily climate dataset. Do not modify the result."""
    path = Path(__file__).with_name("dwd_kl.toml")
    return tomllib.loads(path.read_text(encoding="utf-8"))
