import numpy as np
import pandas as pd
import rasterio
from pyproj import Transformer
from rasterio.transform import xy
from rasterio.windows import from_bounds

from sitetwin import config
from sitetwin.etl import sources
from sitetwin.etl.cells import h3_indices

MOLLWEIDE_CRS = "ESRI:54009"


def read_ghs_cells() -> pd.DataFrame:
    """GHS-POP residents summed per H3 cell, reading only the window covering Sofia."""
    archive = sources.download(sources.GHS_URL, sources.GHS_FILE)
    to_mollweide = Transformer.from_crs(config.STORAGE_SRID, MOLLWEIDE_CRS, always_xy=True)
    to_lonlat = Transformer.from_crs(MOLLWEIDE_CRS, config.STORAGE_SRID, always_xy=True)
    with rasterio.open(f"zip://{archive.as_posix()}!/{sources.GHS_TIF}") as raster:
        bounds = to_mollweide.transform_bounds(*config.SOFIA_BOUNDS)
        window = from_bounds(*bounds, transform=raster.transform).round_offsets().round_lengths()
        values = raster.read(1, window=window)
        transform = raster.window_transform(window)
    rows, cols = np.nonzero(values > 0)
    x, y = xy(transform, rows, cols)
    lon, lat = to_lonlat.transform(np.asarray(x), np.asarray(y))
    return (
        pd.DataFrame({"h3_index": h3_indices(lon, lat), "ghs_pop": values[rows, cols]})
        .groupby("h3_index", as_index=False)["ghs_pop"]
        .sum()
    )
