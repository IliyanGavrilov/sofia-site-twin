import geopandas as gpd

from sitetwin import config


def area_m2(geometry: gpd.GeoSeries) -> gpd.GeoSeries:
    """Planar area in square metres of geometries stored in WGS84."""
    return geometry.to_crs(config.METRIC_SRID).area


def centroids(geometry: gpd.GeoSeries) -> gpd.GeoSeries:
    """Centroids computed in the metric CRS and returned in WGS84."""
    return geometry.to_crs(config.METRIC_SRID).centroid.to_crs(config.STORAGE_SRID)
