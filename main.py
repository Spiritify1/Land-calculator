from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import requests

app = FastAPI(title="Small-Scale Land Production Engine")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

class ParcelRequest(BaseModel):
    parcel_id: str
    latitude: float
    longitude: float
    total_acres: float
    wet_acres_reported: float = 0.0
    steep_or_rocky_acres: float = 0.0

def fetch_usda_soil(lat: float, lon: float) -> str:
    """Queries live USDA Soil Data Access (SDA) REST API for dominant soil."""
    url = "https://usda.gov"
    query = f"""
    SELECT TOP 1 muname FROM mapunit mu
    INNER JOIN component c ON mu.mukey = c.mukey
    WHERE mu.mukey IN (
        SELECT * FROM SDA_Get_Mukey_from_intersection_with_WktWgs84('POINT({lon} {lat})')
    )
    """
    try:
        res = requests.post(url, json={"query": query, "format": "JSON"}, timeout=6)
        data = res.json()
        return data["Table"][0][0]
    except Exception:
        return "Loam / Silt Loam (Baseline Estimate)"

@app.post("/analyze-parcel")
def analyze_parcel(parcel: ParcelRequest):
    soil_type = fetch_usda_soil(parcel.latitude, parcel.longitude)
    
    # Deduct owner ground-truthed constraints from usable crop acreage
    usable_acres = max(
        0.0,
        parcel.total_acres - parcel.wet_acres_reported - parcel.steep_or_rocky_acres
    )
    
    recommendations = [
        {
            "production_type": "Hay / Rotational Grazing",
            "recommended_acres": round(usable_acres * 0.65, 2),
            "suitability_score": 88,
            "est_annual_net_per_acre": 420
        },
        {
            "production_type": "Silvopasture / Agroforestry",
            "recommended_acres": round((usable_acres * 0.35) + parcel.steep_or_rocky_acres, 2),
            "suitability_score": 82,
            "est_annual_net_per_acre": 650
        },
        {
            "production_type": "Wetland Conservation / Apiary Buffer",
            "recommended_acres": round(parcel.wet_acres_reported, 2),
            "suitability_score": 94 if parcel.wet_acres_reported > 0 else 60,
            "est_annual_net_per_acre": 280
        }
    ]

    return {
        "parcel_id": parcel.parcel_id,
        "dominant_soil": soil_type,
        "total_acres": parcel.total_acres,
        "usable_acres": round(usable_acres, 2),
        "recommendations": recommendations
    }
from fastapi.responses import FileResponse
import geopandas as gpd
from shapely.geometry import Point, Polygon

@app.get("/download-template")
def download_template():
    gpkg_path = "/tmp/land_survey.gpkg"

    # 1. Parcel Boundary (Polygon)
    gpd.GeoDataFrame(
        {"parcel_id": ["SAMPLE-001"], "owner_name": [""]},
        geometry=[Polygon([(-83.01, 36.40), (-83.00, 36.40), (-83.00, 36.41), (-83.01, 36.41)])],
        crs="EPSG:4326"
    ).to_file(gpkg_path, layer="parcel_boundary", driver="GPKG")

    # 2. Field Pins (Point)
    gpd.GeoDataFrame(
        {"feature_type": ["Water Source"], "water_detail": ["Spring"], "notes": [""]},
        geometry=[Point(-83.005, 36.405)],
        crs="EPSG:4326"
    ).to_file(gpkg_path, layer="field_pins", driver="GPKG")

    # 3. Constraint Zones (Polygon)
    gpd.GeoDataFrame(
        {"constraint_type": ["Wet Spot"], "calculated_acres": [0.0], "notes": [""]},
        geometry=[Polygon([(-83.006, 36.404), (-83.004, 36.404), (-83.004, 36.406), (-83.006, 36.406)])],
        crs="EPSG:4326"
    ).to_file(gpkg_path, layer="constraint_zones", driver="GPKG")

    return FileResponse(gpkg_path, filename="land_survey.gpkg")
