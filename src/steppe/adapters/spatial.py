from pyproj import Geod
from shapely.geometry import Polygon
from shapely.geometry.polygon import orient

from steppe.domain import SteppeContour


class SpatialService:
    def __init__(self):
        self.geod = Geod(ellps="WGS84")

    def calculate_m2(self, contour: SteppeContour) -> float:
        polygon = orient(Polygon(contour.rings[0], contour.rings[1:]), sign=1.0)
        area, _ = self.geod.geometry_area_perimeter(polygon)
        return abs(area)
