# -*- coding: utf-8 -*-
"""
Created on Wed Dec  9 16:16:39 2026

@author: andre
"""
# The Electric Shift - Danish car fleet 1993-2026, everything in one file
#
# Needs (in the same folder as this script):
#   your Datafordeler API key (the map is downloaded the first time, saved as kommuner.zip)
#   data/clean/national_fuel.csv        fuel mix for Denmark, 1993-2026
#   data/clean/municipality_share.csv   electric share per municipality, 2018-2026
# Run it, then open http://127.0.0.1:8050
import os
import json
import requests
import pandas as pd
import geopandas as gpd
import dash
from dash import html
from dash import dcc
from dash.dependencies import Input, Output
import plotly.express as px
import plotly.graph_objects as go

# the folder with the data folder (change this if you move them)
os.chdir(r"C:\Users\andre\OneDrive\Skrivebord\Python\Geo")
print("Looking for the files in:", os.getcwd())

app = dash.Dash(__name__)


# ---------- 1. the map: the 98 municipalities from DAGI (Datafordeler) ----------
# Your API key from portal.datafordeler.dk
API_KEY = "eVQKXBchqHsYo4QaIOHFPWwbmZ4THp5CBwKPPN1XTYud9AAKxO4aDl9i7nQdnN5a61Z77eVQw61FQU0u6N4T2WWkpqc71EGbm"

# Download the map once. Next time the saved kommuner.zip is used.
if not os.path.exists("kommuner.zip"):
    url = "https://api.datafordeler.dk/FileDownloads/GetFile"
    parameters = {
        "Register": "DAGI",
        "LatestTotalForEntity": "Kommuneinddeling",
        "Type": "Current",
        "Format": "gpkg",
        "apikey": API_KEY
    }
    response = requests.get(url, params=parameters, timeout=300)
    print("DAGI status:", response.status_code)
    if response.status_code != 200:
        print(response.text[:500])
    response.raise_for_status()
    with open("kommuner.zip", "wb") as f:
        f.write(response.content)
    print("Saved kommuner.zip")

# Column names in the DAGI file. Look at the printed columns when the script starts.
# If the names are different, change these two lines.
CODE_COL = "kommunekode"
NAME_COL = "navn"

gdf = gpd.read_file("kommuner.zip")
print(gdf.columns.tolist())
print("CRS:", gdf.crs)
print("Rows:", len(gdf))

# keep only code, name and shape
gdf = gdf[[CODE_COL, NAME_COL, "geometry"]]
gdf.columns = ["code", "name", "geometry"]

# DAGI has codes like "0101"
gdf["code"] = gdf["code"].astype(int)

# Christianso is not one of the 98 municipalities
gdf = gdf[~gdf["name"].str.contains("Christians")]
print("Municipalities on the map:", len(gdf), "(should be 98)")

# Plotly needs longitude/latitude. Big numbers means the file is in metres.
if gdf.total_bounds.max() > 360:
    gdf = gdf.set_crs(epsg=25832, allow_override=True)
elif gdf.crs is None:
    gdf = gdf.set_crs(epsg=4326)
gdf = gdf.to_crs(epsg=4326)

# smaller shapes, faster map
gdf["geometry"] = gdf.geometry.simplify(0.001)

# the map in the format Plotly wants
geo = json.loads(gdf.to_json())


# ---------- 2. the data: your csv files from Statistikbanken ----------
# fuel mix for Denmark (long format: one row per year and fuel)
fuel = pd.read_csv("data/clean/national_fuel.csv", encoding="utf-8-sig")
fuel = fuel.rename(columns={"share_pct": "share"})

# one row per municipality, owner and year
data = pd.read_csv("data/clean/municipality_share.csv", encoding="utf-8-sig")
data = data.rename(columns={"ownership": "owner", "cars_total": "total",
                            "cars_electric": "electric", "electric_share_pct": "ev_share"})

# The csv file has municipality names but no codes, so the map and the data are joined on the name.
# The names are written a little differently, so both are made simple first (small letters, no
# spaces or hyphens, "aa" instead of a-ring). A few names differ more. Write them here if the
# printout below shows municipalities that did not match: "name in your csv": "name in DAGI"
fix = {
    "Copenhagen": "København",
    "Nordfyn": "Nordfyns",
    "Vesthimmerland": "Vesthimmerlands"
}
data["key"] = data["municipality"].replace(fix).str.lower().str.replace("å", "aa").str.replace("[^a-zæø]", "", regex=True)
gdf["key"] = gdf["name"].str.lower().str.replace("å", "aa").str.replace("[^a-zæø]", "", regex=True)

print("In your csv but not on the map:", data[~data["key"].isin(gdf["key"])]["municipality"].unique().tolist())
print("On the map but not in your csv:", gdf[~gdf["key"].isin(data["key"])]["name"].tolist())

# add the DAGI code and name to the data (rows that did not match are dropped)
data = data.merge(gdf[["code", "name", "key"]], on="key")
print("Municipalities with data and a shape:", data["code"].nunique(), "(should be 98)")


# ---------- 3. things the dashboard needs ----------
years = sorted(data["year"].unique().tolist())
owners = data["owner"].unique().tolist()

# one fixed colour scale for all years and owners, so the same colour always means the same share
max_share = data["ev_share"].max()

# Denmark as a whole, to compare a municipality with
denmark = data.groupby(["owner", "year"])[["electric", "total"]].sum().reset_index()
denmark["ev_share"] = denmark["electric"] / denmark["total"] * 100

# the same colour for the same fuel everywhere
fuel_colors = {
    "Electric": "#0072B2",
    "Plug-in hybrid": "#56B4E9",
    "Diesel": "#E69F00",
    "Petrol": "#7F7F7F"
}

# the fuel mix chart does not change, so it has no callback
fuel_figure = px.area(fuel, x="year", y="share", color="fuel",
                      category_orders={"fuel": ["Electric", "Plug-in hybrid", "Diesel", "Petrol"]},
                      color_discrete_map=fuel_colors,
                      labels={"share": "Share of passenger cars (%)", "year": "Year", "fuel": "Fuel"})


# ---------- 4. layout ----------
app.layout = html.Div([
    html.H1("The Electric Shift"),
    html.H3("Visual exploration of the Danish car fleet transition, 1993-2026"),
    html.Div([
        dcc.Graph(id="fuel_graph", figure=fuel_figure)
    ]),
    html.Div([
        dcc.Dropdown(
            id="owner",
            options=[{"label": i, "value": i} for i in owners],
            value="All owners"
        ),
        dcc.Slider(
            id="year",
            min=years[0],
            max=years[-1],
            step=1,
            value=years[-1],
            marks={i: str(i) for i in years}
        )
    ]),
    html.Div([
        dcc.Graph(id="map")
    ], style={"width": "49%", "display": "inline-block"}),
    html.Div([
        dcc.Graph(id="ranking")
    ], style={"width": "49%", "display": "inline-block"}),
    html.Div([
        dcc.Graph(id="trend")
    ])
])


# ---------- 5. callbacks ----------
@app.callback(
    Output(component_id="map", component_property="figure"),
    [
        Input(component_id="year", component_property="value"),
        Input(component_id="owner", component_property="value")
    ]
)
def update_map(year, owner):
    mydata = data[(data["year"] == year) & (data["owner"] == owner)]
    figure = px.choropleth_map(mydata,
                               geojson=geo,
                               locations="code",
                               featureidkey="properties.code",
                               color="ev_share",
                               hover_name="name",
                               range_color=(0, max_share),
                               color_continuous_scale="Blues",
                               map_style="carto-positron",
                               center={"lat": 56.0, "lon": 10.5},
                               zoom=5.6,
                               labels={"ev_share": "Electric share (%)"})
    figure.update_layout(title="Electric cars, " + owner + ", " + str(year),
                         margin=dict(l=0, r=0, t=40, b=0))
    return figure


@app.callback(
    Output(component_id="ranking", component_property="figure"),
    [
        Input(component_id="year", component_property="value"),
        Input(component_id="owner", component_property="value")
    ]
)
def update_ranking(year, owner):
    mydata = data[(data["year"] == year) & (data["owner"] == owner)]
    mydata = mydata.dropna(subset=["ev_share"]).sort_values("ev_share", ascending=False)
    # the 10 highest and the 10 lowest
    mydata = pd.concat([mydata.head(10), mydata.tail(10)])
    figure = px.bar(mydata, x="ev_share", y="name", orientation="h",
                    labels={"ev_share": "Electric share (%)", "name": ""})
    figure.update_yaxes(categoryorder="total ascending")
    figure.update_layout(title="Top 10 and bottom 10 municipalities")
    return figure


@app.callback(
    Output(component_id="trend", component_property="figure"),
    [
        Input(component_id="map", component_property="clickData"),
        Input(component_id="owner", component_property="value")
    ]
)
def update_trend(clickData, owner):
    if clickData is None:
        code = 746    # Skanderborg, until a municipality is clicked on the map
    else:
        code = clickData["points"][0]["location"]
    municipality = data[(data["code"] == code) & (data["owner"] == owner)]
    country = denmark[denmark["owner"] == owner]

    figure = go.Figure()
    figure.add_trace(go.Scatter(x=municipality["year"], y=municipality["ev_share"],
                                mode="lines+markers", name=municipality["name"].iloc[0],
                                line=dict(color="#0072B2")))
    figure.add_trace(go.Scatter(x=country["year"], y=country["ev_share"],
                                mode="lines+markers", name="Denmark",
                                line=dict(color="#7F7F7F")))
    figure.update_layout(title="Click a municipality on the map to compare it with Denmark",
                         xaxis_title="Year", yaxis_title="Electric share (%)")
    return figure


if __name__ == "__main__":
    app.run(debug=False, port=8050)