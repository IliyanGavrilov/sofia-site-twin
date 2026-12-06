import pyogrio

from sitetwin.domain import Weights
from sitetwin.export import recommendations_geopackage
from sitetwin.model.need_index import CityModel
from sitetwin.model.recommend import recommend
from sitetwin.sample import SampleRepository


def test_geopackage_holds_heatmap_and_picks(tmp_path):
    model = CityModel(SampleRepository().load())
    result = recommend(model, 500, Weights(), count=2)
    path = tmp_path / "out.gpkg"
    path.write_bytes(recommendations_geopackage(result))
    layers = dict(pyogrio.list_layers(path))
    counts = {name: pyogrio.read_info(path, layer=name)["features"] for name in layers}
    assert layers == {"need_index": "Polygon", "recommendations": "Point"}
    assert counts == {"need_index": len(model.cells), "recommendations": 2}
