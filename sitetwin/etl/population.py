from dataclasses import dataclass

import pandas as pd

from sitetwin.etl.buildings import MIXED, RESIDENTIAL


@dataclass
class Allocation:
    """Residents per building plus residents of cells that hold no residential building."""

    buildings: pd.Series
    fallback_cells: pd.DataFrame


def residential_area(use_type: pd.Series, floors: pd.Series, footprint_m2: pd.Series) -> pd.Series:
    """Floor area that houses residents; the ground floor of mixed buildings is commercial."""
    housed_floors = floors.where(use_type == RESIDENTIAL, (floors - 1).where(use_type == MIXED, 0))
    return housed_floors * footprint_m2


def _share(part: pd.Series, whole: pd.Series, index: pd.Index) -> pd.Series:
    return (part / whole.where(whole > 0)).reindex(index).fillna(0.0)


def allocate_residents(
    buildings: pd.DataFrame, ghs_cells: pd.DataFrame, district_totals: pd.Series
) -> Allocation:
    """Distribute each district's census total over its buildings and uncovered GHS cells.

    ``buildings`` needs district_id, h3_index, use_type, floors, footprint_m2; ``ghs_cells`` needs
    h3_index, district_id, ghs_pop; ``district_totals`` is indexed by district id. Cells without
    residential floor area but with GHS population take the district share of GHS they hold.
    """
    area = residential_area(buildings["use_type"], buildings["floors"], buildings["footprint_m2"])
    housed_cells = buildings.loc[area > 0, "h3_index"].unique()
    uncovered = ghs_cells[~ghs_cells["h3_index"].isin(housed_cells) & (ghs_cells["ghs_pop"] > 0)]

    districts = district_totals.index
    area_by_district = area.groupby(buildings["district_id"]).sum().reindex(districts).fillna(0.0)
    ghs_by_district = ghs_cells.groupby("district_id")["ghs_pop"].sum()
    uncovered_by_district = uncovered.groupby("district_id")["ghs_pop"].sum().reindex(districts)

    uncovered_share = _share(uncovered_by_district, ghs_by_district, districts)
    uncovered_share = uncovered_share.where(
        (area_by_district > 0) | uncovered_by_district.isna(), 1.0
    )
    uncovered_total = district_totals * uncovered_share
    building_total = district_totals - uncovered_total

    per_area = _share(building_total, area_by_district, districts)
    residents = area * buildings["district_id"].map(per_area)

    per_ghs = _share(uncovered_total, uncovered_by_district, districts)
    fallback = pd.DataFrame(
        {
            "h3_index": uncovered["h3_index"],
            "residents": uncovered["ghs_pop"] * uncovered["district_id"].map(per_ghs),
        }
    )
    return Allocation(buildings=residents, fallback_cells=fallback.reset_index(drop=True))


def ghs_correlation(building_cells: pd.Series, ghs_cells: pd.DataFrame) -> float:
    """Pearson correlation of building-based and GHS residents over all cells of either."""
    ghs = ghs_cells.groupby("h3_index")["ghs_pop"].sum()
    both = pd.concat([building_cells, ghs], axis=1, keys=["buildings", "ghs"]).fillna(0.0)
    return float(both["buildings"].corr(both["ghs"]))
