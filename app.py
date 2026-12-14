import pandas as pd
import dash
from dash import html
from dash import dcc
from dash.dependencies import Input, Output
import plotly.express as px
import os
import json
import geopandas as gpd

# use the folder this script is in, so it works on every computer
os.chdir(os.path.dirname(os.path.abspath(__file__)))

app = dash.Dash(__name__)

# ---------- the data ----------
fuel = pd.read_csv('data/clean/national_fuel.csv')
data = pd.read_csv('data/clean/municipality_share.csv')

# ---------- the map: the 98 municipalities from DAGI (Datafordeler) ----------
gdf = gpd.read_file('kommuner.zip')
gdf = gdf[['kommunekode', 'navn', 'geometry']]
gdf.columns = ['code', 'name', 'geometry']
gdf['code'] = gdf['code'].astype(int)

# Christianso is not one of the 98 municipalities
gdf = gdf[~gdf['name'].str.contains('Christians')]

# Plotly needs longitude/latitude
if gdf.crs is None:
    gdf = gdf.set_crs(epsg=25832)
gdf = gdf.to_crs(epsg=4326)
gdf['geometry'] = gdf.geometry.simplify(0.001)
geo = json.loads(gdf.to_json())

# join the data and the map on the municipality name
fix = {
    'Copenhagen': 'København',
    'Nordfyn': 'Nordfyns',
    'Vesthimmerland': 'Vesthimmerlands'
}
data['key'] = data['municipality'].replace(fix).str.lower().str.replace('å', 'aa').str.replace('[^a-zæø]', '', regex=True)
gdf['key'] = gdf['name'].str.lower().str.replace('å', 'aa').str.replace('[^a-zæø]', '', regex=True)
data = data.merge(gdf[['code', 'name', 'key']], on='key')
print("Municipalities with data and a shape:", data['code'].nunique(), "(should be 98)")

# Denmark as a whole, to compare a municipality with
denmark = data.groupby(['ownership', 'year'])[['cars_electric', 'cars_total']].sum().reset_index()
denmark['electric_share_pct'] = denmark['cars_electric'] / denmark['cars_total'] * 100
denmark['name'] = 'Denmark'

# ---------- lists for the dropdowns and the slider ----------
fuel_types = fuel['fuel'].unique().tolist()
fuel_types.append('all')

owners = data['ownership'].unique().tolist()

years = data['year'].unique().tolist()

# the same colour for the same fuel everywhere
colors = {
    'Electric': '#0072B2',
    'Plug-in hybrid': '#56B4E9',
    'Diesel': '#E69F00',
    'Petrol': '#7F7F7F'
}

# one fixed colour scale, so the same colour always means the same share
max_share = data['electric_share_pct'].max()

# ---------- layout ----------
app.layout = html.Div([
        html.H1("The Electric Shift"),
        html.H3("Visual exploration of the Danish car fleet transition, 1993-2026"),
        html.Div([
            dcc.Dropdown(
                id='fuel_type',
                options=[{'label': i, 'value': i} for i in fuel_types],
                value='all'
            )
        ]),
        html.Div([
            dcc.Graph(id='fuel_chart')
        ]),
        html.Div([
            dcc.Dropdown(
                id='owner',
                options=[{'label': i, 'value': i} for i in owners],
                value='Households'
            )
        ]),
        html.Div([
            dcc.Slider(
                id='year',
                min=min(years),
                max=max(years),
                step=1,
                value=max(years),
                marks={i: str(i) for i in years}
            )
        ]),
        html.Div([
            dcc.Graph(id='map')
        ], style={'width': '49%', 'display': 'inline-block'}),
        html.Div([
            dcc.Graph(id='ranking')
        ], style={'width': '49%', 'display': 'inline-block'}),
        html.Div([
            dcc.Graph(id='trend')
        ])
])


# ---------- (a) fuel mix for Denmark ----------
@app.callback(
    Output(component_id='fuel_chart', component_property='figure'),
    [
        Input(component_id='fuel_type', component_property='value')
    ]
)
def update_fuel(fuel_type):
    mydata = fuel
    if fuel_type != 'all':
        mydata = fuel[ fuel["fuel"] == fuel_type ]
    fig = px.line(mydata,
                  x="year",
                  y="share_pct",
                  color="fuel",
                  markers=True,
                  color_discrete_map=colors,
                  labels={"share_pct": "Share of passenger cars (%)", "year": "Year", "fuel": "Fuel"},
                  title="Share of each fuel type in the Danish car fleet")
    fig.add_vrect(x0=2018, x1=2026, fillcolor="lightgrey", opacity=0.3, line_width=0)
    return fig


# ---------- (b) map of the electric share ----------
@app.callback(
    Output(component_id='map', component_property='figure'),
    [
        Input(component_id='year', component_property='value'),
        Input(component_id='owner', component_property='value')
    ]
)
def update_map(year, owner):
    mydata = data[ (data["year"] == year) & (data["ownership"] == owner) ]
    fig = px.choropleth_map(mydata,
                            geojson=geo,
                            locations="code",
                            featureidkey="properties.code",
                            color="electric_share_pct",
                            hover_name="name",
                            range_color=(0, max_share),
                            color_continuous_scale="Blues",
                            map_style="carto-positron",
                            center={"lat": 56.0, "lon": 10.5},
                            zoom=5.6,
                            labels={"electric_share_pct": "Electric share (%)"},
                            title="Electric cars, " + owner + ", " + str(year))
    fig.update_layout(margin=dict(l=0, r=0, t=40, b=0))
    return fig


# ---------- (c) top 10 and bottom 10, clicked municipality highlighted ----------
@app.callback(
    Output(component_id='ranking', component_property='figure'),
    [
        Input(component_id='year', component_property='value'),
        Input(component_id='owner', component_property='value'),
        Input(component_id='map', component_property='clickData')
    ]
)
def update_ranking(year, owner, clickData):
    mydata = data[ (data["year"] == year) & (data["ownership"] == owner) ]
    mydata = mydata.sort_values("electric_share_pct", ascending=False)
    mydata = pd.concat([mydata.head(10), mydata.tail(10)])

    code = 746    # Skanderborg, until a municipality is clicked
    if clickData is not None:
        code = clickData["points"][0]["location"]

    mydata["color"] = "not_highlighted"
    mydata.loc[mydata["code"] == code, "color"] = "highlighted"

    fig = px.bar(mydata,
                 x="electric_share_pct",
                 y="name",
                 orientation="h",
                 color="color",
                 color_discrete_map={"highlighted": "#0072B2", "not_highlighted": "lightgrey"},
                 labels={"electric_share_pct": "Electric share (%)", "name": ""},
                 title="Top 10 and bottom 10 municipalities")
    fig.update_yaxes(categoryorder="total ascending")
    fig.update_layout(showlegend=False)
    return fig


# ---------- (d) clicked municipality compared with Denmark ----------
@app.callback(
    Output(component_id='trend', component_property='figure'),
    [
        Input(component_id='map', component_property='clickData'),
        Input(component_id='owner', component_property='value')
    ]
)
def update_trend(clickData, owner):
    code = 746    # Skanderborg, until a municipality is clicked
    if clickData is not None:
        code = clickData["points"][0]["location"]

    municipality = data[ (data["code"] == code) & (data["ownership"] == owner) ]
    country = denmark[ denmark["ownership"] == owner ]
    mydata = pd.concat([municipality, country])

    fig = px.line(mydata,
                  x="year",
                  y="electric_share_pct",
                  color="name",
                  markers=True,
                  color_discrete_sequence=["#0072B2", "#7F7F7F"],
                  labels={"electric_share_pct": "Electric share (%)", "year": "Year", "name": ""},
                  title="Click a municipality on the map to compare it with Denmark")
    return fig


# enter: http://localhost:8050
if __name__ == '__main__':
    app.run(debug=False, port=8050)
