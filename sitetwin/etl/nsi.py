from importlib.resources import files

import pandas as pd

NSI_CSV = "reference/nsi_2021_districts.csv"


def nsi_districts() -> pd.DataFrame:
    """Census 2021 population per district with columns id, district, population."""
    with files("sitetwin.etl").joinpath(NSI_CSV).open(encoding="utf-8") as source:
        return pd.read_csv(source)
