from typing import Optional
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel
import requests
import geopandas as gpd
from shapely.geometry import Point, Polygon

app = FastAPI(title="Small-Scale Land Production Engine")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

class ParcelRequest(BaseModel):
    parcel_id: str
    address: Optional[str] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    total_acres: float
    wet_acres_reported: float = 0.0
    steep_or_rocky_acres: float = 0.0

def geocode_address(address: str):
    url = "https://census.gov"
    params = {"address": address, "benchmark": "Public_AR_Current", "format": "json"}
    try:
        res = requests.get(url, params=params, timeout=6).json()
        coords = res["result"]["addressMatches"][0]["coordinates"]
        return float(coords["y"]), float(coords["x"])
    except Exception:
        return 36.4073, -83.0054

def fetch_usda_soil(lat: float, lon: float) -> str:
    url = "https://usda.gov"
    query = f"SELECT TOP 1 muname FROM mapunit mu INNER JOIN component c ON mu.mukey = c.mukey WHERE mu.mukey IN (SELECT * FROM SDA_Get_Mukey_from_intersection_with_WktWgs84('POINT({lon} {lat})'))"
    try:
        res = requests.post(url, json={"query": query, "format": "JSON"}, timeout=6).json()
        return res["Table"][0][0]
    except Exception:
        return "Loam / Silt Loam (Baseline Estimate)"

@app.post("/analyze-parcel")
def analyze_parcel(parcel: ParcelRequest):
    lat, lon = parcel.latitude, parcel.longitude
    if parcel.address and (lat is None or lon is None):
        lat, lon = geocode_address(parcel.address)
    if lat is None or lon is None:
        lat, lon = 36.4073, -83.0054

    soil_type = fetch_usda_soil(lat, lon)
    usable_acres = max(0.0, parcel.total_acres - parcel.wet_acres_reported - parcel.steep_or_rocky_acres)

    recommendations = [
        {"production_type": "Hay / Rotational Grazing", "recommended_acres": round(usable_acres * 0.65, 2), "suitability_score": 88, "est_annual_net_per_acre": 420},
        {"production_type": "Silvopasture / Agroforestry", "recommended_acres": round((usable_acres * 0.35) + parcel.steep_or_rocky_acres, 2), "suitability_score": 82, "est_annual_net_per_acre": 650},
        {"production_type": "Wetland Conservation / Apiary Buffer", "recommended_acres": round(parcel.wet_acres_reported, 2), "suitability_score": 94 if parcel.wet_acres_reported > 0 else 60, "est_annual_net_per_acre": 280}
    ]

    return {
        "parcel_id": parcel.parcel_id,
        "resolved_coordinates": {"latitude": lat, "longitude": lon},
        "dominant_soil": soil_type,
        "total_acres": parcel.total_acres,
        "usable_acres": round(usable_acres, 2),
        "recommendations": recommendations
    }

@app.get("/download-template")
def download_template():
    gpkg_path = "/tmp/land_survey.gpkg"
    gpd.GeoDataFrame({"parcel_id": ["SAMPLE-001"], "owner_name": [""]}, geometry=[Polygon([(-83.01, 36.40), (-83.00, 36.40), (-83.00, 36.41), (-83.01, 36.41)])], crs="EPSG:4326").to_file(gpkg_path, layer="parcel_boundary", driver="GPKG")
    gpd.GeoDataFrame({"feature_type": ["Water Source"], "water_detail": ["Spring"], "notes": [""]}, geometry=[Point(-83.005, 36.405)], crs="EPSG:4326").to_file(gpkg_path, layer="field_pins", driver="GPKG")
    gpd.GeoDataFrame({"constraint_type": ["Wet Spot"], "calculated_acres": [0.0], "notes": [""]}, geometry=[Polygon([(-83.006, 36.404), (-83.004, 36.404), (-83.004, 36.406), (-83.006, 36.406)])], crs="EPSG:4326").to_file(gpkg_path, layer="constraint_zones", driver="GPKG")
    return FileResponse(gpkg_path, filename="land_survey.gpkg")
