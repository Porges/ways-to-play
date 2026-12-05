#!/usr/bin/env python3
"""Export the maps defined by generate_maps.ps1 with PyQGIS."""

from __future__ import annotations

import argparse
import dataclasses
import math
import os
import shutil
import sys
import urllib.request
import zipfile
from pathlib import Path


DATASET_NAME = "ne_10m_admin_1_states_provinces_lakes"
DATASET_URL = (
    "https://naciscdn.org/naturalearth/10m/cultural/"
    "ne_10m_admin_1_states_provinces_lakes.zip"
)
PROJECTION_MAX_REGIONAL_SPAN = 120
CANVAS_PADDING = 0.08
MIN_REGIONAL_SPAN_METRES = 4_000_000
REGIONAL_FRAMING_AREA_FRACTION = 0.999
DETAIL_PIXELS = 1.5
REGIONAL_TARGET_WIDTH_PIXELS = 800
GLOBAL_TARGET_WIDTH_PIXELS = 1200
LAYOUT_WIDTH_MM = 211.667
MIN_LAYOUT_RATIO = 0.75
MAX_LAYOUT_RATIO = 1.5
# Light-mode map tokens sourced from site_root/css/main.css.
COLOUR_PRIMARY = "#24499b"
COLOUR_LIGHT = "#dedbd4"
COLOUR_READING = "#fcfaf7"
COLOUR_BLACK = "#252a2e"
COLOUR_RED = "#ac3225"
COLOUR_ACCENT = "#f8e2d8"

# Map-specific tokens chosen alongside the site palette.
COLOUR_SEA = "#edf4f5"
COLOUR_SEA_LIGHT = "#f5f9f9"
COLOUR_SEA_SHADE = "#d5e6ea"
COLOUR_COAST_GLOW = "#f5fbfb"
SEA_GRADIENT_RADIUS = "95%"
COLOUR_SECONDARY = "#c6dbef"
COLOUR_COASTLINE = "#98afb2"
COLOUR_INLAND_BORDER = "#aaa49d"

# Stroke weights are in output pixels and sit beside the palette above.
COASTLINE_WIDTH = 0.7
INLAND_BORDER_WIDTH = 0.3
SECONDARY_BORDER_WIDTH = 0.65
SELECTED_BORDER_WIDTH = 0.45
SELECTION_DOT_RADIUS_PIXELS = 3
SELECTION_DOT_HALO_PIXELS = 1.5
LABEL_FONT_ASSET = "AlegreyaSans-Regular.woff2"
LIVE_LABEL_HALO_WIDTH = 15.5
LABEL_HALO_OPACITY = 0.95


@dataclasses.dataclass(frozen=True)
class MapDefinition:
    name: str
    kind: str
    locations: tuple[str, ...]
    secondary: tuple[str, ...] = ()
    global_central_longitude: float | None = None


MAP_DEFINITIONS = (
    MapDefinition("Pong", "province", ("MY-03", "TH")),
    MapDefinition("Morabaraba", "country", ("ZA", "LS", "BW", "MZ", "SZ", "ZW")),
    MapDefinition(
        "CrownAndAnchor",
        "country",
        (
            "IN", "NP", "CN", "AU", "GB", "VN", "TH", "LA", "ID", "MM",
            "MY", "BN", "JM", "BM", "NZ", "CA", "KH", "MG", "BT", "BD",
        ),
        global_central_longitude=0.0,
    ),
    MapDefinition(
        "PigeonTickets",
        "province",
        (
            "CN-GD", "NZ-WGN", "NZ-AUK", "NZ-OTA", "AU-VIC", "US-CA",
            "US-HI", "CA-BC", "US-NY", "US-WA", "US-OR", "US-NV", "MO",
            "HK", "MY-10", "ZA", "GB-LND",
        ),
    ),
    MapDefinition("Ceki", "country", ("ID", "MY", "SG", "BN"), ("TH",)),
    MapDefinition("Sheded", "country", ("ET", "ER")),
    MapDefinition("OichoKabu", "country", ("JP", "AU", "PG", "SB")),
    MapDefinition(
        "Fantan",
        "country",
        (
            "CN", "US", "NZ", "AU", "GB", "ZA", "CU", "PE", "TH", "CA",
            "PH", "MY", "VN", "MO", "KH", "LA",
        ),
    ),
    MapDefinition(
        "Euchre", "country", ("AU", "NZ", "CK", "FJ", "TO", "US", "CA", "GB")
    ),
    MapDefinition(
        "LambsAndTigers", "province", ("IN-AP", "IN-TG", "IN-KA", "IN-TN")
    ),
    MapDefinition(
        "Horseshoe", "country", ("MY", "MN", "CN", "KR", "TH", "IN", "KH")
    ),
)


@dataclasses.dataclass(frozen=True)
class PreparedLayers:
    countries: object
    ice: object
    land: object
    coastlines: object
    borders: object


def download_dataset(destination: Path) -> Path:
    archive = destination.with_suffix(".zip")
    shapefile = destination / f"{DATASET_NAME}.shp"
    if not shapefile.is_file():
        print(f"Downloading Natural Earth data into {destination}...")
        destination.mkdir(parents=True, exist_ok=True)
        try:
            request = urllib.request.Request(
                DATASET_URL, headers={"User-Agent": "ways-to-play PyQGIS exporter"}
            )
            with urllib.request.urlopen(request) as response:
                archive.write_bytes(response.read())
            with zipfile.ZipFile(archive) as data:
                data.extractall(destination)
        finally:
            archive.unlink(missing_ok=True)

    if not shapefile.is_file():
        raise FileNotFoundError(f"Expected Natural Earth shapefile at {shapefile}")
    return shapefile


def export_with_qgis(
    shapefile: Path,
    definitions: list[MapDefinition],
    output_directory: Path,
    layout_font: Path | None,
) -> None:
    try:
        from qgis.PyQt.QtGui import QFontDatabase
        from qgis.core import (
            QgsApplication,
            QgsProject,
            QgsVectorLayer,
        )
    except ImportError as error:
        raise RuntimeError(
            "PyQGIS is unavailable. Run this script through "
            "export_maps_qgis.ps1 or the QGIS OSGeo4W Python environment."
        ) from error

    application = QgsApplication([], False)
    if prefix_path := os.environ.get("QGIS_PREFIX_PATH"):
        QgsApplication.setPrefixPath(prefix_path, True)
    application.initQgis()
    try:
        if layout_font is not None:
            font_id = QFontDatabase.addApplicationFont(str(layout_font))
            if font_id < 0 or "Alegreya Sans" not in QFontDatabase.applicationFontFamilies(font_id):
                raise RuntimeError(f"QGIS could not load Alegreya Sans from {layout_font}")
        project = QgsProject.instance()
        project.clear()
        source = QgsVectorLayer(str(shapefile), "Natural Earth admin level 1", "ogr")
        if not source.isValid():
            raise RuntimeError(f"QGIS could not open {shapefile}")

        for required_field in ("iso_a2", "iso_3166_2"):
            if source.fields().indexFromName(required_field) < 0:
                raise RuntimeError(f"{shapefile} is missing the {required_field} field")

        output_directory.mkdir(parents=True, exist_ok=True)
        if layout_font is not None:
            source_font = Path(__file__).resolve().parent / "input-fonts" / "AlegreyaSans" / LABEL_FONT_ASSET
            shutil.copyfile(source_font, output_directory / LABEL_FONT_ASSET)
        prepared = prepare_base_layers(source)

        for definition in definitions:
            export_map(
                definition,
                source,
                prepared,
                output_directory,
                project,
                live_text=layout_font is not None,
            )
    finally:
        application.exitQgis()


def prepare_base_layers(source):
    countries = build_dissolved_layer(
        source,
        "all-countries",
        lambda feature: str(feature["iso_a2"]) != "AQ",
    )
    ice = build_dissolved_layer(
        source,
        "ice-only-land",
        lambda feature: str(feature["iso_a2"]) == "AQ",
    )
    land = merge_layer(countries, "land-masses")
    coastlines, borders = build_country_boundary_layers(countries)
    return PreparedLayers(countries, ice, land, coastlines, borders)


def merge_layer(source, name: str):
    from PyQt6.QtCore import QMetaType
    from qgis.core import QgsFeature, QgsField, QgsGeometry, QgsVectorLayer

    geometries = [feature.geometry() for feature in source.getFeatures()]
    layer = QgsVectorLayer("MultiPolygon", name, "memory")
    layer.setCrs(source.crs())
    layer.dataProvider().addAttributes([QgsField("kind", QMetaType.Type.QString)])
    layer.updateFields()
    feature = QgsFeature(layer.fields())
    feature.setAttributes(["land"])
    feature.setGeometry(QgsGeometry.unaryUnion(geometries))
    layer.dataProvider().addFeature(feature)
    layer.updateExtents()
    return layer


def copy_layer(source, name: str | None = None, predicate=None):
    from qgis.core import Qgis, QgsFeature, QgsVectorLayer

    copied = QgsVectorLayer(
        "MultiPolygon" if source.geometryType() == Qgis.GeometryType.Polygon
        else "MultiLineString",
        name or source.name(),
        "memory",
    )
    copied.setCrs(source.crs())
    copied.dataProvider().addAttributes(source.fields().toList())
    copied.updateFields()
    for feature in source.getFeatures():
        if predicate is not None and not predicate(feature):
            continue
        output = QgsFeature(copied.fields())
        output.setAttributes(feature.attributes())
        output.setGeometry(feature.geometry())
        copied.dataProvider().addFeature(output)
    copied.updateExtents()
    return copied


def build_dissolved_layer(source, name: str, predicate):
    from PyQt6.QtCore import QMetaType
    from qgis.core import (
        QgsFeature,
        QgsField,
        QgsGeometry,
        QgsVectorLayer,
    )

    layer = QgsVectorLayer("MultiPolygon?crs=EPSG:4326", name, "memory")
    if not layer.isValid():
        raise RuntimeError(f"Could not create memory layer {name}")
    layer.dataProvider().addAttributes(
        [
            QgsField("iso_a2", QMetaType.Type.QString),
            QgsField("country_name", QMetaType.Type.QString),
        ]
    )
    layer.updateFields()

    groups: dict[str, list[QgsGeometry]] = {}
    names: dict[str, str] = {}
    for feature in source.getFeatures():
        if not predicate(feature):
            continue
        country = str(feature["iso_a2"])
        groups.setdefault(country, []).append(feature.geometry())
        names.setdefault(country, str(feature["admin"] or country))

    provider = layer.dataProvider()
    for country, geometries in groups.items():
        feature = QgsFeature(layer.fields())
        feature.setAttributes([country, names[country]])
        geometry = QgsGeometry.unaryUnion(geometries)
        feature.setGeometry(geometry)
        provider.addFeature(feature)
    layer.updateExtents()
    return layer


def build_country_boundary_layers(source):
    from PyQt6.QtCore import QMetaType
    from qgis.core import QgsFeature, QgsField, QgsGeometry, QgsVectorLayer

    countries: dict[str, QgsGeometry] = {}
    for feature in source.getFeatures():
        country = str(feature["iso_a2"] or "")
        if country and country != "AQ":
            countries[country] = feature.geometry()
    land = QgsGeometry.unaryUnion(list(countries.values()))
    country_boundaries = QgsGeometry.unaryUnion(
        [
            QgsGeometry(geometry.constGet().boundary())
            for geometry in countries.values()
        ]
    )
    coast = QgsGeometry(land.constGet().boundary())
    interior = country_boundaries.difference(coast.buffer(1e-5, 1)).mergeLines()
    if interior.isNull():
        raise RuntimeError(f"Could not merge inland borders: {interior.lastError()}")

    def line_layer(name, geometry):
        layer = QgsVectorLayer("MultiLineString?crs=EPSG:4326", name, "memory")
        layer.dataProvider().addAttributes(
            [QgsField("kind", QMetaType.Type.QString)]
        )
        layer.updateFields()
        feature = QgsFeature(layer.fields())
        feature.setAttributes([name])
        feature.setGeometry(geometry)
        layer.dataProvider().addFeature(feature)
        layer.updateExtents()
        return layer

    return line_layer("coastlines", coast), line_layer("country-borders", interior)


def selected_location_name(feature, location: str, kind: str) -> str:
    if "-" not in location:
        return str(feature["admin"] or location)
    return str(feature["name_en"] or feature["name"] or location)


def matches_location(feature, location: str, kind: str) -> bool:
    country = str(feature["iso_a2"] or "")
    if kind == "country":
        return country == location
    province = str(feature["iso_3166_2"] or "")
    return (
        province == location
        or ("-" not in location and country == location)
    )


def build_selected_layer(source, definition):
    from PyQt6.QtCore import QMetaType
    from qgis.core import QgsFeature, QgsField, QgsGeometry, QgsVectorLayer

    groups: dict[str, list] = {}
    labels: dict[str, str] = {}
    for feature in source.getFeatures():
        for location in definition.locations:
            if not matches_location(feature, location, definition.kind):
                continue
            groups.setdefault(location, []).append(feature.geometry())
            labels.setdefault(
                location,
                selected_location_name(feature, location, definition.kind),
            )

    missing = set(definition.locations) - groups.keys()
    if missing:
        raise ValueError(
            f"{definition.name}: Natural Earth did not contain requested locations "
            f"{', '.join(sorted(missing))}"
        )

    layer = QgsVectorLayer(
        "MultiPolygon?crs=EPSG:4326", f"{definition.name}-selected", "memory"
    )
    layer.dataProvider().addAttributes(
        [
            QgsField("location", QMetaType.Type.QString),
            QgsField("label", QMetaType.Type.QString),
        ]
    )
    layer.updateFields()
    provider = layer.dataProvider()
    for location in definition.locations:
        feature = QgsFeature(layer.fields())
        feature.setAttributes([location, labels[location]])
        geometry = QgsGeometry.unaryUnion(groups[location])
        feature.setGeometry(geometry)
        provider.addFeature(feature)
    layer.updateExtents()
    return layer, labels


def selection_centre(centroids) -> tuple[float, float, float, float]:
    if not centroids:
        raise RuntimeError("Cannot centre a map without selected geometry")

    longitudes = [math.radians(point.x()) for point in centroids]
    longitude = math.degrees(
        math.atan2(
            sum(math.sin(value) for value in longitudes),
            sum(math.cos(value) for value in longitudes),
        )
    )
    latitude = sum(point.y() for point in centroids) / len(centroids)
    longitude_span = circular_longitude_span([point.x() for point in centroids])
    latitude_span = max(point.y() for point in centroids) - min(
        point.y() for point in centroids
    )
    return longitude, latitude, longitude_span, latitude_span


def circular_longitude_span(longitudes: list[float]) -> float:
    sorted_longitudes = sorted(value % 360 for value in longitudes)
    gaps = [
        (sorted_longitudes[index + 1] - sorted_longitudes[index])
        for index in range(len(sorted_longitudes) - 1)
    ]
    gaps.append(sorted_longitudes[0] + 360 - sorted_longitudes[-1])
    return 360 - max(gaps)


def selection_projection(centroids, *, global_central_longitude: float | None = None):
    from qgis.core import QgsCoordinateReferenceSystem

    longitude, latitude, longitude_span, latitude_span = selection_centre(centroids)
    if (
        global_central_longitude is None
        and longitude_span <= PROJECTION_MAX_REGIONAL_SPAN
        and latitude_span <= 100
    ):
        crs = QgsCoordinateReferenceSystem.fromProj(
            f"+proj=laea +lat_0={latitude:.6f} +lon_0={longitude:.6f} "
            "+datum=WGS84 +units=m +no_defs +type=crs"
        )
        name = (
            f"centred Lambert azimuthal equal-area "
            f"({latitude:.2f}°, {longitude:.2f}°)"
        )
        is_global = False
    else:
        if global_central_longitude is not None:
            longitude = global_central_longitude
        elif longitude < -120:
            longitude = ((longitude - 30 + 180) % 360) - 180
        crs = QgsCoordinateReferenceSystem.fromProj(
            f"+proj=robin +lon_0={longitude:.6f} +over +datum=WGS84 "
            "+units=m +no_defs +type=crs"
        )
        name = f"Robinson world projection centred at {longitude:.2f}°E"
        is_global = True

    if not crs.isValid():
        raise RuntimeError(f"QGIS rejected the selected projection {name}")
    return crs, name, longitude, is_global


def regional_framing_vertices(layer, transform):
    vertices = []
    for feature in layer.getFeatures():
        geometry = feature.geometry()
        geometry.transform(transform)
        parts = geometry.asGeometryCollection() if geometry.isMultipart() else [geometry]
        ranked_parts = sorted(
            ((part.area(), part) for part in parts),
            key=lambda entry: entry[0],
            reverse=True,
        )
        target_area = REGIONAL_FRAMING_AREA_FRACTION * sum(
            area for area, _ in ranked_parts
        )
        covered_area = 0.0
        for area, part in ranked_parts:
            vertices.extend(part.vertices())
            covered_area += area
            if covered_area >= target_area:
                break
    if not vertices:
        raise RuntimeError("Selected geometry has no vertices")
    return [(point.x(), point.y()) for point in vertices]


def projected_bounds(points: list[tuple[float, float]]):
    xs = [point[0] for point in points]
    ys = [point[1] for point in points]
    return min(xs), min(ys), max(xs), max(ys)


def fitted_dimensions(
    bounds, ratio: float, minimum_span: float = 0, padding_factor: float = CANVAS_PADDING
):
    minimum_x, minimum_y, maximum_x, maximum_y = bounds
    width = maximum_x - minimum_x
    height = maximum_y - minimum_y
    if width < minimum_span and height < minimum_span:
        scale = minimum_span / max(width, height)
        width *= scale
        height *= scale
    padding = max(width, height) * padding_factor
    width += 2 * padding
    height += 2 * padding
    if width / height < ratio:
        width = height * ratio
    else:
        height = width / ratio
    return width, height


def fitted_extent(
    bounds,
    ratio: float,
    rectangle_type,
    *,
    minimum_span: float = 0,
    padding_factor: float = CANVAS_PADDING,
):
    minimum_x, minimum_y, maximum_x, maximum_y = bounds
    width, height = fitted_dimensions(
        bounds, ratio, minimum_span, padding_factor
    )
    centre_x = (minimum_x + maximum_x) / 2
    centre_y = (minimum_y + maximum_y) / 2
    return rectangle_type(
        centre_x - width / 2,
        centre_y - height / 2,
        centre_x + width / 2,
        centre_y + height / 2,
    )


def world_bounds(transform, central_longitude: float):
    from qgis.core import QgsPointXY

    points = [
        transform.transform(
            QgsPointXY(central_longitude + longitude, latitude)
        )
        for longitude in (-180, -135, -90, -45, 0, 45, 90, 135, 180)
        for latitude in (-89.99, -60, -30, 0, 30, 60, 89.99)
    ]
    return projected_bounds([(point.x(), point.y()) for point in points])


def layout_ratio(bounds, is_global: bool) -> float:
    width = bounds[2] - bounds[0]
    height = bounds[3] - bounds[1]
    if is_global:
        return width / height
    return max(MIN_LAYOUT_RATIO, min(MAX_LAYOUT_RATIO, width / height))


def wrap_geometry(geometry, central_longitude: float, *, antipode=None):
    from qgis.core import QgsGeometry

    polygons = (
        geometry.asMultiPolygon()
        if geometry.isMultipart()
        else [geometry.asPolygon()]
    )
    if antipode is not None and geometry.intersects(antipode):
        polygons = [
            polygon for polygon in polygons
            if not QgsGeometry.fromPolygonXY(polygon).intersects(antipode)
        ]
    for polygon in polygons:
        flattened = [point for ring in polygon for point in ring]
        if not flattened:
            continue
        average_longitude = sum(point.x() for point in flattened) / len(flattened)
        shift = 360 * round((central_longitude - average_longitude) / 360)
        if not shift:
            continue
        for ring in polygon:
            for point in ring:
                point.setX(point.x() + shift)
    return QgsGeometry.fromMultiPolygonXY(polygons)


def clip_world_geometry(geometry, window):
    from qgis.core import Qgis, QgsGeometry, QgsPointXY

    window_bounds = window.boundingBox()
    west, east = window_bounds.xMinimum(), window_bounds.xMaximum()
    pieces = []
    for polygon in geometry.asMultiPolygon() if geometry.isMultipart() else [geometry.asPolygon()]:
        part = QgsGeometry.fromPolygonXY(polygon)
        bounds = part.boundingBox()
        first = math.ceil((west - bounds.xMaximum()) / 360)
        last = math.floor((east - bounds.xMinimum()) / 360)
        for turn in range(first, last + 1):
            shift = 360 * turn
            copy = QgsGeometry(part)
            if shift:
                copy.translate(shift, 0)
            if bounds.xMinimum() + shift < west or bounds.xMaximum() + shift > east:
                copy = copy.intersection(window)
                if copy.isNull():
                    raise RuntimeError(f"Could not clip world polygon: {copy.lastError()}")
            parts = copy.asGeometryCollection() if copy.isMultipart() else [copy]
            for clipped in parts:
                # A copy that just touches the window can intersect as a line or point.
                if clipped.type() != Qgis.GeometryType.Polygon:
                    continue
                rings = clipped.asPolygon()
                if not rings:
                    continue
                for ring in rings:
                    for i in range(len(ring) - 1, 0, -1):
                        a, b = ring[i - 1], ring[i]
                        if a.x() == b.x() and a.x() in (west, east):
                            steps = math.ceil(abs(b.y() - a.y()))
                            # A meridian bends after projection; do not project it as one chord.
                            ring[i:i] = [
                                QgsPointXY(a.x(), a.y() + (b.y() - a.y()) * step / steps)
                                for step in range(1, steps)
                            ]
                pieces.append(rings)
    wrapped = QgsGeometry.fromMultiPolygonXY(pieces)
    if pieces and not wrapped.isGeosValid():
        wrapped = QgsGeometry.unaryUnion([QgsGeometry.fromPolygonXY(p) for p in pieces])
        if wrapped.isNull() or not wrapped.isGeosValid():
            raise RuntimeError(f"Could not join wrapped polygon pieces: {wrapped.lastError()}")
        wrapped.convertToMultiType()
    return wrapped


def wrap_layer(layer, central_longitude: float, *, antipode=None, window=None):
    provider = layer.dataProvider()
    changes = {
        feature.id(): (
            clip_world_geometry(feature.geometry(), window) if window is not None
            else wrap_geometry(feature.geometry(), central_longitude, antipode=antipode)
        )
        for feature in layer.getFeatures()
    }
    if not provider.changeGeometryValues(changes):
        raise RuntimeError(f"Could not wrap {layer.name()} around the antimeridian")
    layer.updateExtents()


def remove_small_polygon_parts(geometry, minimum_area: float):
    from qgis.core import QgsGeometry

    if geometry.isMultipart() and geometry.wkbType().name.endswith("Collection"):
        polygons = []
        for part in geometry.asGeometryCollection():
            if "Polygon" not in part.wkbType().name:
                continue
            polygons.extend(
                part.asMultiPolygon()
                if part.isMultipart()
                else [part.asPolygon()]
            )
    else:
        polygons = (
            geometry.asMultiPolygon()
            if geometry.isMultipart()
            else [geometry.asPolygon()]
        )
    retained = []
    for polygon in polygons:
        if QgsGeometry.fromPolygonXY(polygon).area() >= minimum_area:
            retained.append(polygon)
    if not retained:
        return geometry
    return QgsGeometry.fromMultiPolygonXY(retained)


def projected_layer(
    layer,
    target_crs,
    project,
    tolerance: float | None,
    *,
    keep_location: bool = False,
    clip_extent=None,
):
    from qgis.core import (
        QgsCoordinateTransform,
        QgsFeature,
        QgsGeometry,
        QgsVectorLayer,
    )

    projected = QgsVectorLayer(
        "MultiPolygon",
        layer.name(),
        "memory",
    )
    projected.setCrs(target_crs)
    projected.dataProvider().addAttributes(layer.fields().toList())
    projected.updateFields()
    transform = QgsCoordinateTransform(layer.crs(), target_crs, project)
    for feature in layer.getFeatures():
        output = QgsFeature(projected.fields())
        output.setAttributes(feature.attributes())
        geometry = feature.geometry()
        geometry.transform(transform)
        if clip_extent is not None:
            geometry = geometry.intersection(QgsGeometry.fromRect(clip_extent))
        if tolerance is not None:
            geometry = geometry.simplify(tolerance)
            if not geometry.isEmpty():
                geometry = remove_small_polygon_parts(geometry, tolerance * tolerance * 4)
        elif not geometry.isEmpty():
            geometry = remove_small_polygon_parts(geometry, 0)
        if geometry.isEmpty() or not geometry.isGeosValid():
            if keep_location:
                geometry = feature.geometry()
                geometry.transform(transform)
            else:
                continue
        output.setGeometry(geometry)
        projected.dataProvider().addFeature(output)
    projected.updateExtents()
    return projected


def projected_line_layer(
    layer, target_crs, project, tolerance: float, clip_extent
):
    from qgis.core import (
        QgsCoordinateTransform,
        QgsFeature,
        QgsGeometry,
        QgsVectorLayer,
    )

    projected = QgsVectorLayer("MultiLineString", layer.name(), "memory")
    projected.setCrs(target_crs)
    projected.dataProvider().addAttributes(layer.fields().toList())
    projected.updateFields()
    transform = QgsCoordinateTransform(layer.crs(), target_crs, project)
    for feature in layer.getFeatures():
        output = QgsFeature(projected.fields())
        output.setAttributes(feature.attributes())
        geometry = feature.geometry()
        geometry.transform(transform)
        geometry = geometry.intersection(QgsGeometry.fromRect(clip_extent))
        geometry = geometry.simplify(tolerance)
        if not geometry.isEmpty():
            output.setGeometry(geometry)
            projected.dataProvider().addFeature(output)
    projected.updateExtents()
    return projected


def boundary_line_layer(polygon_layer, name: str, *, transform, seam: float):
    from PyQt6.QtCore import QMetaType
    from qgis.core import Qgis, QgsFeature, QgsField, QgsGeometry, QgsPointXY, QgsVectorLayer

    geometry = QgsGeometry.unaryUnion(
        [feature.geometry() for feature in polygon_layer.getFeatures()]
    )
    layer = QgsVectorLayer("MultiLineString", name, "memory")
    layer.setCrs(polygon_layer.crs())
    layer.dataProvider().addAttributes(
        [QgsField("kind", QMetaType.Type.QString)]
    )
    layer.updateFields()
    feature = QgsFeature(layer.fields())
    feature.setAttributes([name])
    boundary = QgsGeometry(geometry.constGet().boundary())

    def on_seam(point):
        # Robinson's y depends only on latitude. Inverting at x=0 avoids a PROJ domain error at the edge.
        latitude = transform.transform(
            QgsPointXY(0, point.y()), Qgis.TransformDirection.Reverse
        ).y()
        longitude = seam if point.x() < 0 else seam + 360
        edge = transform.transform(QgsPointXY(longitude, latitude))
        return abs(point.x() - edge.x()) < 1

    coast = []
    for line in boundary.asMultiPolyline() if boundary.isMultipart() else [boundary.asPolyline()]:
        run = []
        prior_on_seam = False
        for point in line:
            current_on_seam = on_seam(point)
            if prior_on_seam and current_on_seam:
                if len(run) > 1:
                    coast.append(run)
                run = []
            run.append(point)
            prior_on_seam = current_on_seam
        if len(run) > 1:
            coast.append(run)
    feature.setGeometry(QgsGeometry.fromMultiPolylineXY(coast))
    layer.dataProvider().addFeature(feature)
    layer.updateExtents()
    return layer


def configure_labels(layer, extent, is_global: bool, dot_ids: set[int], *, live_text: bool):
    from PyQt6.QtGui import QColor, QFont
    from qgis.core import (
        Qgis,
        QgsLineSymbol,
        QgsPalLayerSettings,
        QgsPalLabeling,
        QgsProperty,
        QgsPropertyCollection,
        QgsRenderContext,
        QgsSimpleLineCallout,
        QgsTextBufferSettings,
        QgsTextFormat,
        QgsTextRenderer,
        QgsVectorLayerSimpleLabeling,
    )

    size_points = 10 if is_global else 16
    text = QgsTextFormat()
    text.setFont(QFont("Alegreya Sans" if live_text else "Arial", size_points))
    text.setSize(size_points)
    text.setSizeUnit(Qgis.RenderUnit.Points)
    text.setColor(QColor(COLOUR_BLACK))
    text.setOrientation(Qgis.TextOrientation.Horizontal)
    halo_mm = 0.0
    if not live_text:
        buffer = QgsTextBufferSettings()
        buffer.setEnabled(True)
        buffer.setColor(QColor(COLOUR_READING))
        buffer.setSize(0.5)
        buffer.setSizeUnit(Qgis.RenderUnit.Millimeters)
        buffer.setOpacity(LABEL_HALO_OPACITY)
        text.setBuffer(buffer)
        halo_mm = 2 * buffer.size()

    settings = QgsPalLayerSettings()
    settings.fieldName = "label"
    settings.isExpression = False
    settings.placement = Qgis.LabelPlacement.Horizontal
    settings.autoWrapLength = 16
    settings.useMaxLineLengthForAutoWrap = True
    settings.displayAll = False
    settings.priority = 10
    settings.rotation = 0
    # Enabling outside candidates here makes QGIS require full containment for interior candidates.
    settings.fitInPolygonOnly = False
    settings.setPolygonPlacementFlags(
        Qgis.LabelPolygonPlacementFlag.AllowPlacementInsideOfPolygon
    )
    settings.preserveRotation = False

    context = QgsRenderContext()
    context.setScaleFactor(96 / 25.4)
    map_units_per_mm = extent.width() / LAYOUT_WIDTH_MM
    outside_ids = []
    for feature in layer.getFeatures():
        geometry = feature.geometry()
        if feature.id() in dot_ids:
            outside_ids.append(str(feature.id()))
            continue
        lines = QgsPalLabeling.splitToLines(
            feature["label"], "", settings.autoWrapLength, True
        )
        width_mm = QgsTextRenderer.textWidth(context, text, lines) / context.scaleFactor()
        height_mm = QgsTextRenderer.textHeight(
            context, text, lines, Qgis.TextLayoutMode.Labeling
        ) / context.scaleFactor()
        width = (width_mm + halo_mm) * map_units_per_mm
        height = (height_mm + halo_mm) * map_units_per_mm
        bounds = max(geometry.asGeometryCollection(), key=lambda part: part.area()).boundingBox()
        if bounds.width() < width or bounds.height() < height:
            outside_ids.append(str(feature.id()))
    if outside_ids:
        properties = QgsPropertyCollection()
        needs_leader = f"$id IN ({', '.join(outside_ids)})"
        properties.setProperty(
            QgsPalLayerSettings.Property.PolygonLabelOutside,
            QgsProperty.fromExpression(f"CASE WHEN {needs_leader} THEN 'force' END"),
        )
        properties.setProperty(
            QgsPalLayerSettings.Property.LabelDistance,
            QgsProperty.fromExpression(f"CASE WHEN {needs_leader} THEN 8 ELSE @value END"),
        )
        settings.setDataDefinedProperties(properties)

    callout = QgsSimpleLineCallout()
    callout.setEnabled(True)
    callout.setLineSymbol(QgsLineSymbol.createSimple(
        {"line_color": COLOUR_PRIMARY, "line_width": "0.095", "line_width_unit": "MM"}
    ))
    callout.setMinimumLength(2)
    callout.setMinimumLengthUnit(Qgis.RenderUnit.Millimeters)
    settings.setCallout(callout)
    settings.setFormat(text)
    layer.setLabeling(QgsVectorLayerSimpleLabeling(settings))
    layer.setLabelsEnabled(True)


def export_map(definition, source, prepared, output_directory, project, *, live_text: bool):
    from PyQt6.QtGui import QColor
    from qgis.core import (
        Qgis,
        QgsCoordinateTransform,
        QgsGeometry,
        QgsLayoutExporter,
        QgsLayoutItemMap,
        QgsLayoutPoint,
        QgsLayoutSize,
        QgsPointXY,
        QgsPrintLayout,
        QgsRectangle,
    )

    selected, _ = build_selected_layer(source, definition)
    selection_centroids = [
        feature.geometry().centroid().asPoint() for feature in selected.getFeatures()
    ]
    destination_crs, projection_name, central_longitude, is_global = (
        selection_projection(
            selection_centroids,
            global_central_longitude=definition.global_central_longitude,
        )
    )
    context_land = copy_layer(prepared.countries, "all-countries")
    ice_layer = copy_layer(prepared.ice, "ice-only-land")

    requested_countries = {
        location.split("-", 1)[0] for location in definition.locations
    }
    requested_countries.update(definition.secondary)
    secondary = copy_layer(
        prepared.countries,
        f"{definition.name}-secondary",
        lambda feature: str(feature["iso_a2"]) in requested_countries,
    )

    raw_layers = [selected, ice_layer, context_land]
    secondary_fill = None
    if definition.kind == "province" or definition.secondary:
        raw_layers.insert(1, secondary)
    coastline = border_layer = None
    if not is_global:
        coastline = copy_layer(prepared.coastlines)
        border_layer = copy_layer(prepared.borders)

    if not is_global:
        # A polygon spanning the LAEA singularity can clip to the entire map.
        _, latitude, _, _ = selection_centre(selection_centroids)
        antipode = QgsGeometry.fromPointXY(
            QgsPointXY(central_longitude % 360 - 180, -latitude)
        )
    else:
        antipode = None
    window = (
        QgsGeometry.fromRect(QgsRectangle(central_longitude - 180, -90, central_longitude + 180, 90))
        if is_global else None
    )
    for map_layer in raw_layers:
        wrap_layer(
            map_layer, central_longitude,
            antipode=antipode if map_layer is context_land else None,
            window=window,
        )

    transform = QgsCoordinateTransform(source.crs(), destination_crs, project)
    if is_global:
        globe_bounds = world_bounds(transform, central_longitude)
        ratio = layout_ratio(globe_bounds, True)
        extent = fitted_extent(
            globe_bounds, ratio, QgsRectangle, padding_factor=0
        )
    else:
        content_layers = (
            [selected, secondary]
            if definition.kind == "province" or definition.secondary
            else [selected]
        )
        content_bounds = projected_bounds([
            point
            for content_layer in content_layers
            for point in regional_framing_vertices(content_layer, transform)
        ])
        ratio = layout_ratio(content_bounds, False)
        extent = fitted_extent(
            content_bounds,
            ratio,
            QgsRectangle,
            minimum_span=MIN_REGIONAL_SPAN_METRES,
        )

    target_width_pixels = (
        GLOBAL_TARGET_WIDTH_PIXELS if is_global else REGIONAL_TARGET_WIDTH_PIXELS
    )
    display_height_pixels = target_width_pixels / ratio
    tolerance = max(
        extent.width() * DETAIL_PIXELS / target_width_pixels,
        extent.height() * DETAIL_PIXELS / display_height_pixels,
    )
    projected_raw_layers = [
        projected_layer(
            map_layer,
            destination_crs,
            project,
            None if is_global and map_layer is context_land else tolerance,
            keep_location=map_layer is selected,
            clip_extent=None if map_layer is selected else extent,
        )
        for map_layer in raw_layers
    ]
    if coastline is not None and border_layer is not None:
        projected_coastline = projected_line_layer(
            coastline, destination_crs, project, tolerance, extent
        )
        projected_borders = projected_line_layer(
            border_layer, destination_crs, project, tolerance, extent
        )
        style_line_layer(projected_coastline, COLOUR_COASTLINE, COASTLINE_WIDTH)
        style_line_layer(
            projected_borders, COLOUR_INLAND_BORDER, INLAND_BORDER_WIDTH
        )
        projected_raw_layers.insert(1, projected_borders)
        projected_raw_layers.insert(2, projected_coastline)
    elif is_global:
        merged_land = merge_layer(
            projected_raw_layers[-1], "global-land-masses"
        )
        projected_raw_layers[-1] = projected_layer(
            merged_land, destination_crs, project, tolerance
        )
        if not projected_raw_layers[-1].featureCount():
            raise RuntimeError(f"Could not simplify global land for {definition.name}")
        projected_coastline = boundary_line_layer(
            projected_raw_layers[-1], "global-coastlines",
            transform=transform, seam=central_longitude - 180,
        )
        style_line_layer(projected_coastline, COLOUR_COASTLINE, COASTLINE_WIDTH)
        projected_raw_layers.insert(1, projected_coastline)

    layers = projected_raw_layers
    style_layer(layers[-1], COLOUR_LIGHT)
    style_layer(layers[-2], COLOUR_SEA)
    if definition.kind == "province" or definition.secondary:
        secondary_index = layers.index(next(
            layer for layer in layers
            if layer.name() == f"{definition.name}-secondary"
        ))
        secondary_fill = layers[secondary_index]
        style_layer(
            secondary_fill,
            COLOUR_SECONDARY,
            outline=(COLOUR_COASTLINE, SECONDARY_BORDER_WIDTH),
        )
    style_layer(
        layers[0],
        COLOUR_SECONDARY,
        outline=(COLOUR_PRIMARY, SELECTED_BORDER_WIDTH),
    )
    dot_anchors = {}
    for feature in layers[0].getFeatures():
        part = max(feature.geometry().asGeometryCollection(), key=lambda part: part.area())
        if part.area() < 4 * tolerance * tolerance:
            point = part.pointOnSurface().asPoint()
            dot_anchors[feature.id()] = (point.x(), point.y())
    configure_labels(layers[0], extent, is_global, set(dot_anchors), live_text=live_text)

    project.addMapLayers(layers, False)
    layout = QgsPrintLayout(project)
    layout.initializeDefaults()
    layout.setName(definition.name)
    width_mm = LAYOUT_WIDTH_MM
    height_mm = width_mm / ratio
    page = layout.pageCollection().page(0)
    page.setPageSize(QgsLayoutSize(width_mm, height_mm, Qgis.LayoutUnit.Millimeters))
    page.setBackgroundColor(QColor(COLOUR_SEA))

    map_item = QgsLayoutItemMap(layout)
    map_item.attemptMove(QgsLayoutPoint(0, 0, Qgis.LayoutUnit.Millimeters))
    map_item.attemptResize(
        QgsLayoutSize(width_mm, height_mm, Qgis.LayoutUnit.Millimeters)
    )
    map_item.setCrs(destination_crs)
    map_item.setLayers(layers)
    map_item.setBackgroundColor(QColor(COLOUR_SEA))
    map_item.setBackgroundEnabled(True)
    map_item.setFrameEnabled(False)
    layout.addLayoutItem(map_item)

    map_item.setMapRotation(0)
    map_item.setExtent(extent)

    output_path = output_directory / f"{definition.name}.svg"
    settings = QgsLayoutExporter.SvgExportSettings()
    settings.forceVectorOutput = True
    if live_text:
        settings.textRenderFormat = Qgis.TextRenderFormat.AlwaysText
    settings.simplifyGeometries = False
    settings.exportMetadata = False
    exporter = QgsLayoutExporter(layout)
    result = exporter.exportToSvg(str(output_path), settings)
    if result != QgsLayoutExporter.ExportResult.Success:
        raise RuntimeError(f"QGIS failed to export {output_path}: {result}")

    label_results = exporter.labelingResults().get(map_item.uuid())
    if label_results is None:
        raise RuntimeError(f"QGIS did not return label placements for {output_path}")
    map_extent = map_item.extent()
    for callout in label_results.calloutsWithinRectangle(map_extent):
        if callout.layerID == layers[0].id() and callout.featureId in dot_anchors:
            point = callout.destination()
            dot_anchors[callout.featureId] = (point.x(), point.y())
    dot_positions = {
        feature_id: (
            (x - map_extent.xMinimum()) / map_extent.width(),
            (map_extent.yMaximum() - y) / map_extent.height(),
        )
        for feature_id, (x, y) in dot_anchors.items()
    }
    label_bounds = {}
    for label in label_results.allLabels():
        if label.layerID == layers[0].id() and not label.isUnplaced:
            bounds = label.labelRect
            label_bounds[label.featureId] = (
                (bounds.xMinimum() - map_extent.xMinimum()) / map_extent.width(),
                (map_extent.yMaximum() - bounds.yMaximum()) / map_extent.height(),
                bounds.width() / map_extent.width(),
                bounds.height() / map_extent.height(),
            )

    selected_metadata = [
        (feature.id(), feature["label"], polygon_count(feature.geometry()))
        for feature in layers[0].getFeatures()
    ]
    country_metadata = {}
    if not is_global:
        for fill, layer in ((COLOUR_LIGHT, layers[-1]), (COLOUR_SECONDARY, secondary_fill)):
            if layer is not None:
                country_metadata[fill] = [
                    (feature["country_name"], polygon_count(feature.geometry()))
                    for feature in layer.getFeatures()
                ]
    finalise_svg(
        output_path, ratio, target_width_pixels, selected_metadata, label_bounds,
        country_metadata, dot_positions, live_text=live_text,
    )
    print(
        f"Exported {output_path} ({layers[0].featureCount()} selected locations, "
        f"{projection_name}, north-up)"
    )

    project.removeMapLayers([layer.id() for layer in layers])


def polygon_count(geometry) -> int:
    return len(geometry.asMultiPolygon()) if geometry.isMultipart() else 1


def style_layer(layer, fill, *, outline: tuple[str, float] | None = None):
    from qgis.core import QgsFillSymbol, QgsSingleSymbolRenderer

    properties = {"color": fill, "outline_style": "no"}
    if outline is not None:
        colour, width = outline
        properties.update(
            outline_style="solid",
            outline_color=colour,
            outline_width=str(width),
            outline_width_unit="Pixel",
        )
    symbol = QgsFillSymbol.createSimple(properties)
    layer.setRenderer(QgsSingleSymbolRenderer(symbol))


def style_line_layer(layer, stroke, width):
    from qgis.core import QgsLineSymbol, QgsSingleSymbolRenderer

    symbol = QgsLineSymbol.createSimple(
        {
            "line_color": stroke,
            "line_width": str(width),
            "line_width_unit": "Pixel",
        }
    )
    layer.setRenderer(QgsSingleSymbolRenderer(symbol))


def add_coastal_glow(root, defs, namespace):
    import xml.etree.ElementTree as element_tree

    svg = f"{{{namespace['svg']}}}"
    parents = {child: parent for parent in root.iter() for child in parent}
    groups = root.findall(".//svg:g", namespace)
    land = next(g for g in groups if g.get("fill") == COLOUR_LIGHT and len(g))
    coasts = [
        g for g in groups if g.get("fill") == "none"
        and g.get("stroke") == COLOUR_COASTLINE and len(g)
    ]
    if not coasts:
        return

    glow_filter = element_tree.SubElement(
        defs, f"{svg}filter",
        {
            "id": "coastal-glow", "filterUnits": "userSpaceOnUse",
            "x": "0", "y": "0", "width": "100%", "height": "100%",
        },
    )
    element_tree.SubElement(
        glow_filter, f"{svg}feMorphology",
        {"in": "SourceAlpha", "operator": "dilate", "radius": "5"},
    )
    element_tree.SubElement(
        glow_filter, f"{svg}feGaussianBlur", {"stdDeviation": "16", "result": "soft-edge"}
    )
    element_tree.SubElement(
        glow_filter, f"{svg}feFlood",
        {"flood-color": COLOUR_COAST_GLOW, "flood-opacity": "0.4"},
    )
    element_tree.SubElement(
        glow_filter, f"{svg}feComposite", {"in2": "soft-edge", "operator": "in"}
    )

    glow = element_tree.Element(
        f"{svg}g",
        {"filter": "url(#coastal-glow)", "pointer-events": "none", "aria-hidden": "true"},
    )
    for index, coast in enumerate(coasts):
        coast_id = f"coastline-{index}"
        coast.set("id", coast_id)
        element_tree.SubElement(glow, f"{svg}use", {"href": f"#{coast_id}"})
    parent = parents[land]
    parent.insert(list(parent).index(land), glow)


def finalise_svg(
    path: Path,
    ratio: float,
    target_width_pixels: int,
    selected_metadata: list[tuple[int, str, int]],
    label_bounds: dict[int, tuple[float, float, float, float]],
    country_metadata: dict[str, list[tuple[str, int]]],
    dot_positions: dict[int, tuple[float, float]],
    *,
    live_text: bool,
) -> None:
    import xml.etree.ElementTree as element_tree

    element_tree.register_namespace("", "http://www.w3.org/2000/svg")
    element_tree.register_namespace("xlink", "http://www.w3.org/1999/xlink")
    root = element_tree.parse(path).getroot()
    root.set("width", str(target_width_pixels))
    root.set("height", str(round(target_width_pixels / ratio)))
    namespace = {"svg": "http://www.w3.org/2000/svg"}
    sea_gradient_id = "sea-light"
    defs = root.find("svg:defs", namespace)
    if defs is None:
        defs = element_tree.Element("{http://www.w3.org/2000/svg}defs")
        root.insert(0, defs)
    sea_gradient = element_tree.SubElement(
        defs,
        "{http://www.w3.org/2000/svg}radialGradient",
        {"id": sea_gradient_id, "cx": "22%", "cy": "15%", "r": SEA_GRADIENT_RADIUS},
    )
    element_tree.SubElement(
        sea_gradient,
        "{http://www.w3.org/2000/svg}stop",
        {"offset": "0%", "stop-color": COLOUR_SEA_LIGHT},
    )
    element_tree.SubElement(
        sea_gradient,
        "{http://www.w3.org/2000/svg}stop",
        {"offset": "65%", "stop-color": COLOUR_SEA},
    )
    element_tree.SubElement(
        sea_gradient,
        "{http://www.w3.org/2000/svg}stop",
        {"offset": "100%", "stop-color": COLOUR_SEA_SHADE},
    )
    for group in root.findall(".//svg:g", namespace):
        if group.get("fill") != COLOUR_SEA:
            continue
        paths = group.findall(".//svg:path", namespace)
        geometry = paths[0].get("d", "") if len(paths) == 1 else ""
        if (
            geometry.lstrip().startswith("M0,0 ")
            and f"{LAYOUT_WIDTH_MM}," in geometry
        ):
            group.set("fill", f"url(#{sea_gradient_id})")

    selected_paths = [
        path_element
        for group in root.findall(".//svg:g", namespace)
        if group.get("fill") == COLOUR_SECONDARY and group.get("stroke") == COLOUR_PRIMARY
        for path_element in group.findall(".//svg:path", namespace)
    ]
    path_parents = {
        child: parent
        for parent in root.iter()
        for child in parent
    }
    expected_path_count = sum(count for _, _, count in selected_metadata)
    if len(selected_paths) != expected_path_count:
        raise RuntimeError(
            f"{path}: expected {expected_path_count} selected SVG paths, "
            f"found {len(selected_paths)}"
        )
    path_index = 0
    _, _, svg_width, svg_height = map(float, root.attrib["viewBox"].split())
    label_hover_selectors = []
    for feature_id, name, count in selected_metadata:
        location_paths = selected_paths[path_index : path_index + count]
        parent = path_parents[location_paths[0]] if location_paths else None
        group = element_tree.Element("{http://www.w3.org/2000/svg}g")
        group.set("class", "selected-area")
        area_id = f"area-{path_index}"
        group.set("id", area_id)
        group.set("aria-label", name)
        title = element_tree.Element("{http://www.w3.org/2000/svg}title")
        title.text = name
        group.append(title)
        if location_paths:
            first_index = list(parent).index(location_paths[0])
            for path_element in location_paths:
                parent.remove(path_element)
                if feature_id not in dot_positions:
                    group.append(path_element)
            if feature_id in dot_positions:
                x, y = dot_positions[feature_id]
                group.set("fill", COLOUR_PRIMARY)
                group.set("stroke", COLOUR_READING)
                element_tree.SubElement(group, "{http://www.w3.org/2000/svg}circle", {
                    "class": "selection-dot",
                    "cx": f"{x * svg_width:.3f}",
                    "cy": f"{y * svg_height:.3f}",
                    "r": f"{SELECTION_DOT_RADIUS_PIXELS * svg_width / target_width_pixels:.3f}",
                    "stroke-width": f"{2 * SELECTION_DOT_HALO_PIXELS * svg_width / target_width_pixels:.3f}",
                    "paint-order": "stroke fill",
                })
                # Qt's map and callouts are already in the root; paint the dot over them.
                root.append(group)
            else:
                parent.insert(first_index, group)
            if feature_id in label_bounds:
                x, y, width, height = label_bounds[feature_id]
                hitbox_id = f"label-hitbox-{path_index}"
                hitbox = element_tree.SubElement(
                    root,
                    "{http://www.w3.org/2000/svg}rect",
                    {
                        "id": hitbox_id,
                        "class": "label-hitbox",
                        "x": f"{x * svg_width:.3f}",
                        "y": f"{y * svg_height:.3f}",
                        "width": f"{width * svg_width:.3f}",
                        "height": f"{height * svg_height:.3f}",
                        "aria-hidden": "true",
                    },
                )
                element_tree.SubElement(
                    hitbox, "{http://www.w3.org/2000/svg}title"
                ).text = name
                label_hover_selectors.append(f"svg:has(> #{hitbox_id}:hover) #{area_id}")
        path_index += count

    for fill, countries in country_metadata.items():
        shapes = [
            shape
            for parent in root.findall(".//svg:g", namespace)
            if parent.get("fill") == fill
            for shape in parent
            if shape.tag in ("{http://www.w3.org/2000/svg}polygon", "{http://www.w3.org/2000/svg}path")
        ]
        expected = sum(count for _, count in countries)
        if len(shapes) != expected:
            raise RuntimeError(
                f"{path}: expected {expected} country shapes for {fill}, found {len(shapes)}"
            )
        index = 0
        for name, count in countries:
            group = element_tree.Element(
                "{http://www.w3.org/2000/svg}g",
                {"class": "context-country", "aria-label": name},
            )
            element_tree.SubElement(group, "{http://www.w3.org/2000/svg}title").text = name
            parts = shapes[index : index + count]
            parent = path_parents[parts[0]]
            first = list(parent).index(parts[0])
            parent.insert(first, group)
            for shape in parts:
                parent.remove(shape)
                group.append(shape)
            index += count
    secondary_groups = [
        group for group in root.findall(".//svg:g", namespace)
        if group.get("fill") == COLOUR_SECONDARY and group.get("stroke") == COLOUR_COASTLINE
    ]
    if secondary_groups:
        style_secondary_areas(defs, secondary_groups, svg_width / target_width_pixels)

    style = element_tree.Element("{http://www.w3.org/2000/svg}style")
    hover_style = f"{{ fill: {COLOUR_RED}; stroke: {COLOUR_ACCENT}; }}"
    style.text = (
        ".selected-area { cursor: pointer; transition: fill 120ms ease; } "
        ".label-hitbox { cursor: pointer; fill: none; pointer-events: all; } "
        f".selected-area:hover {hover_style}"
    )
    if label_hover_selectors:
        style.text += f" {', '.join(label_hover_selectors)} {hover_style}"
    if country_metadata:
        style.text += (
            " .context-country { cursor: pointer; }"
            f" .context-country:hover {{ fill: {COLOUR_RED}; }}"
            f' g[fill="none"][stroke="{COLOUR_COASTLINE}"],'
            f' g[fill="none"][stroke="{COLOUR_INLAND_BORDER}"] {{ pointer-events: none; }}'
        )
    root.insert(0, style)
    if live_text:
        style.text += live_label_style(root, namespace, path, bool(label_bounds))
    for path_element in root.findall(".//svg:path", namespace):
        path_element.set("vector-effect", "non-scaling-stroke")
    add_coastal_glow(root, defs, namespace)
    element_tree.ElementTree(root).write(
        path, encoding="utf-8", xml_declaration=True
    )


def style_secondary_areas(defs, groups, units_per_pixel: float) -> None:
    import xml.etree.ElementTree as element_tree

    svg = "{http://www.w3.org/2000/svg}"
    tile = f"{8 * units_per_pixel:.3f}"
    pattern = element_tree.SubElement(defs, f"{svg}pattern", {
        "id": "secondary-land",
        "patternUnits": "userSpaceOnUse",
        "patternTransform": "rotate(45)",
        "width": tile,
        "height": tile,
    })
    element_tree.SubElement(pattern, f"{svg}rect", {
        "width": tile, "height": tile, "fill": COLOUR_LIGHT,
    })
    element_tree.SubElement(pattern, f"{svg}rect", {
        "width": f"{3 * units_per_pixel:.3f}", "height": tile, "fill": COLOUR_SECONDARY,
    })
    for group in groups:
        group.set("fill", "url(#secondary-land)")


def live_label_style(root, namespace, path: Path, has_labels: bool) -> str:
    labels = root.findall(".//svg:text", namespace)
    if not labels and not has_labels:
        return ""
    if not labels:
        raise RuntimeError(f"{path}: QGIS placed labels but did not export live text")
    for label in labels:
        if label.get("font-family") != "Alegreya Sans":
            raise RuntimeError(f"{path}: unexpected label font {label.get('font-family')!r}")
        label.set("class", "live-map-label")
    return (
        f" @font-face {{ font-family: Map Alegreya; src: url('{LABEL_FONT_ASSET}') format('woff2'); }}"
        " .live-map-label { font-family: Map Alegreya, sans-serif;"
        f" stroke: {COLOUR_READING}; stroke-width: {LIVE_LABEL_HALO_WIDTH};"
        f" stroke-opacity: {LABEL_HALO_OPACITY};"
        " stroke-linejoin: round; paint-order: stroke fill; }"
    )


def main() -> int:
    script_directory = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--data-directory",
        type=Path,
        default=script_directory / DATASET_NAME,
        help="Directory for the Natural Earth shapefile",
    )
    parser.add_argument(
        "--output-directory",
        type=Path,
        help="Directory receiving the SVG exports",
    )
    parser.add_argument(
        "--layout-font",
        type=Path,
        help="Alegreya Sans Regular TTF for live SVG text; requires --output-directory",
    )
    parser.add_argument(
        "--map",
        action="append",
        dest="maps",
        help="Export only the named map; may be repeated",
    )
    parser.add_argument(
        "--list",
        action="store_true",
        help="List map definitions without loading QGIS or exporting",
    )
    arguments = parser.parse_args()

    definitions = MAP_DEFINITIONS
    if arguments.maps:
        by_name = {definition.name: definition for definition in definitions}
        unknown = sorted(set(arguments.maps) - by_name.keys())
        if unknown:
            parser.error(f"unknown map(s): {', '.join(unknown)}")
        definitions = [by_name[name] for name in arguments.maps]

    if arguments.list:
        for definition in definitions:
            print(
                f"{definition.name}: {definition.kind.title()} "
                f"({', '.join(definition.locations)})"
            )
        return 0

    site_maps = script_directory / "src" / "maps"
    if arguments.layout_font and (
        arguments.output_directory is None or arguments.output_directory.resolve() == site_maps
    ):
        parser.error("live text requires a separate --output-directory outside the site's maps directory")
    shapefile = download_dataset(arguments.data_directory)
    export_with_qgis(
        shapefile, definitions, arguments.output_directory or site_maps, arguments.layout_font
    )
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, RuntimeError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        raise SystemExit(1)
