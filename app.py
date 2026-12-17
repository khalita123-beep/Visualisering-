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

# white background on every chart (less ink that carries no data)
px.defaults.template = 'plotly_white'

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

# city vs countryside: Statistics Denmark's five municipality groups (English names from DST)
groups = pd.read_csv('data/clean/kommunegrupper.csv')
group_names = {
    'Hovedstadskommuner': 'Capital',
    'Storbykommuner': 'Metropolitan',
    'Provinsbykommuner': 'Provincial',
    'Oplandskommuner': 'Commuter',
    'Landkommuner': 'Rural'
}
groups['group'] = groups['group'].replace(group_names)
group_order = ['Capital', 'Metropolitan', 'Provincial', 'Commuter', 'Rural']
data = data.merge(groups, on='code')

bygroup = data.groupby(['group', 'ownership', 'year'])[['cars_electric', 'cars_total']].sum().reset_index()
bygroup['electric_share_pct'] = bygroup['cars_electric'] / bygroup['cars_total'] * 100

# Denmark as a whole, to compare a municipality with
denmark = data.groupby(['ownership', 'year'])[['cars_electric', 'cars_total']].sum().reset_index()
denmark['electric_share_pct'] = denmark['cars_electric'] / denmark['cars_total'] * 100
denmark['name'] = 'Denmark'

# ---------- lists for the dropdowns and the slider ----------
fuel_types = fuel['fuel'].unique().tolist()
fuel_types.append('all')

owners = data['ownership'].unique().tolist()

years = data['year'].unique().tolist()

# ---------- one colour scheme for the whole dashboard ----------
# blue = electric / the thing in focus, grey = context
# owners get their own colours, so they never look like a fuel type
focus = '#0072B2'
context = 'lightgrey'
owner_colors = {
    'Households': '#009E73',
    'Businesses': '#CC79A7'
}

# one fixed colour scale per owner type for all years, so the same colour always means the same share
# (households only go up to about 22%, businesses much higher, so they get their own scale)
max_share = data.groupby('ownership')['electric_share_pct'].max()


# small helper: the municipality code from a click on the map (Skanderborg before any click)
def clicked_code(clickData):
    code = 746
    if clickData is not None:
        code = clickData["points"][0]["location"]
    return code


# ---------- layout ----------
app.layout = html.Div([
        html.H1("The Electric Shift"),
        html.H3("Visual exploration of the Danish car fleet transition, 1993-2026"),

        # 1. history
        html.Div([
            html.H2("1. How has the Danish car fleet changed since 1993?"),
            html.P("Each line is the share of all passenger cars using one fuel. "
                   "Pick a fuel to highlight it, and move the mouse over a line to see the exact share.")
        ]),
        html.Div([
            html.Label("Highlight a fuel type:"),
            dcc.Dropdown(
                id='fuel_type',
                options=[{'label': i, 'value': i} for i in fuel_types],
                value='Electric'
            )
        ], style={'width': '300px'}),
        html.Div([
            dcc.Graph(id='fuel_chart')
        ]),

        # 2. geography
        html.Div([
            html.H2("2. Which municipalities lead and which lag behind?"),
            html.P("The map shows the share of electric cars in each municipality. "
                   "Click a municipality on the map: it is highlighted in the ranking and shown in all charts below.")
        ]),
        html.Div([
            html.Label("Owner type (changes all charts below):"),
            dcc.Dropdown(
                id='owner',
                options=[{'label': i, 'value': i} for i in owners],
                value='Households'
            )
        ], style={'width': '300px'}),
        html.Div([
            html.Label("Year (changes the map and the ranking):"),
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
        ]),

        # 3. city vs countryside
        html.Div([
            html.H2("3. Is the city ahead of the countryside?"),
            html.P("Statistics Denmark divides the 98 municipalities into five groups, from the capital area to rural municipalities. "
                   "The group of the clicked municipality is highlighted.")
        ]),
        html.Div([
            dcc.Graph(id='groups')
        ]),

        # 4. households vs businesses
        html.Div([
            html.H2("4. Households vs businesses"),
            html.P("Solid lines: the clicked municipality. Dashed lines: Denmark.")
        ]),
        html.Div([
            dcc.Graph(id='owners')
        ]),

        html.P("Data: Statistics Denmark (BIL10, BIL710, municipality groups). Map: DAGI (Datafordeler).")
], style={'fontFamily': 'Arial', 'margin': '20px'})


# ---------- (a) fuel mix for Denmark: chosen fuel highlighted, the rest grey ----------
@app.callback(
    Output(component_id='fuel_chart', component_property='figure'),
    [
        Input(component_id='fuel_type', component_property='value')
    ]
)
def update_fuel(fuel_type):
    mydata = fuel.copy()
    mydata["color"] = "highlighted"
    title = "Share of each fuel type in the Danish car fleet, 1993-2026"
    if fuel_type != 'all':
        mydata["color"] = "not_highlighted"
        mydata.loc[mydata["fuel"] == fuel_type, "color"] = "highlighted"
        start = mydata[ (mydata["fuel"] == fuel_type) & (mydata["year"] == 2018) ]["share_pct"].iloc[0]
        end = mydata[ (mydata["fuel"] == fuel_type) & (mydata["year"] == 2026) ]["share_pct"].iloc[0]
        title = fuel_type + ": " + str(round(start, 1)) + "% in 2018 to " + str(round(end, 1)) + "% in 2026"

    fig = px.line(mydata,
                  x="year",
                  y="share_pct",
                  line_group="fuel",
                  color="color",
                  custom_data=["fuel"],
                  color_discrete_map={"highlighted": focus, "not_highlighted": context},
                  labels={"share_pct": "Share of passenger cars (%)", "year": "Year"},
                  title=title)

    # mouse over a line: fuel, year and share in percent
    fig.update_traces(hovertemplate="<b>%{customdata[0]}</b><br>Year: %{x}<br>Share: %{y:.1f}%<extra></extra>")
    fig.update_traces(selector=dict(name="highlighted"), line_width=4)

    # the name and the 2026 value written directly at the end of each line
    shift = {"Diesel": 9, "Electric": -9}
    last = mydata[ mydata["year"] == 2026 ]
    for i, row in last.iterrows():
        textcolor = "grey"
        if row["color"] == "highlighted":
            textcolor = focus
        fig.add_annotation(x=2026,
                           y=row["share_pct"],
                           text=row["fuel"] + " " + str(round(row["share_pct"], 1)) + "%",
                           showarrow=False,
                           xanchor="left",
                           xshift=8,
                           yshift=shift.get(row["fuel"], 0),
                           font=dict(color=textcolor, size=13))

    fig.add_vrect(x0=2018, x1=2026, fillcolor="lightgrey", opacity=0.2, line_width=0,
                  annotation_text="2018-2026: municipality data", annotation_position="top left")
    fig.update_layout(showlegend=False, margin=dict(r=170))
    fig.update_xaxes(range=[1993, 2026.5])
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
                            hover_data={"code": False, "electric_share_pct": ":.1f", "group": True},
                            range_color=(0, max_share[owner]),
                            color_continuous_scale="Blues",
                            map_style="carto-positron",
                            center={"lat": 56.0, "lon": 10.5},
                            zoom=5.6,
                            labels={"electric_share_pct": "Electric share (%)", "group": "Group"},
                            title="Electric share, " + owner + ", " + str(year))
    fig.update_layout(margin=dict(l=0, r=0, t=40, b=0))
    return fig


# ---------- (c) top 10 and bottom 10, the clicked municipality always shown ----------
@app.callback(
    Output(component_id='ranking', component_property='figure'),
    [
        Input(component_id='year', component_property='value'),
        Input(component_id='owner', component_property='value'),
        Input(component_id='map', component_property='clickData')
    ]
)
def update_ranking(year, owner, clickData):
    code = clicked_code(clickData)

    mydata = data[ (data["year"] == year) & (data["ownership"] == owner) ]
    mydata = mydata.sort_values("electric_share_pct", ascending=False)
    mydata["rank"] = range(1, len(mydata) + 1)

    selected = mydata[ mydata["code"] == code ]
    mydata = pd.concat([mydata.head(10), mydata.tail(10), selected]).drop_duplicates(subset="code")

    mydata["color"] = "not_highlighted"
    mydata.loc[mydata["code"] == code, "color"] = "highlighted"
    mydata["label"] = mydata["rank"].astype(str) + ". " + mydata["name"]

    title = "Top 10 and bottom 10 of 98"
    if len(selected) > 0:
        title = title + " (" + selected["name"].iloc[0] + " is no. " + str(selected["rank"].iloc[0]) + ")"

    fig = px.bar(mydata,
                 x="electric_share_pct",
                 y="label",
                 orientation="h",
                 color="color",
                 text="electric_share_pct",
                 color_discrete_map={"highlighted": focus, "not_highlighted": context},
                 labels={"electric_share_pct": "Electric share (%)", "label": ""},
                 title=title)
    fig.update_traces(texttemplate="%{text:.1f}%", textposition="outside",
                      hovertemplate="%{y}: %{x:.1f}%<extra></extra>")
    fig.update_yaxes(categoryorder="total ascending")
    fig.update_xaxes(range=[0, max_share[owner] * 1.15])
    fig.update_layout(showlegend=False, height=550)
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
    code = clicked_code(clickData)

    municipality = data[ (data["code"] == code) & (data["ownership"] == owner) ]
    country = denmark[ denmark["ownership"] == owner ]
    mydata = pd.concat([municipality, country])

    fig = px.line(mydata,
                  x="year",
                  y="electric_share_pct",
                  color="name",
                  markers=True,
                  color_discrete_sequence=[focus, "grey"],
                  labels={"electric_share_pct": "Electric share (%)", "year": "Year", "name": ""},
                  title=municipality["name"].iloc[0] + " compared with Denmark (" + owner + ")")
    fig.update_traces(hovertemplate="%{x}: %{y:.1f}%")
    return fig


# ---------- (e) city vs countryside, the group of the clicked municipality highlighted ----------
@app.callback(
    Output(component_id='groups', component_property='figure'),
    [
        Input(component_id='map', component_property='clickData'),
        Input(component_id='owner', component_property='value')
    ]
)
def update_groups(clickData, owner):
    code = clicked_code(clickData)
    selected = data[ data["code"] == code ]
    name = selected["name"].iloc[0]
    group = selected["group"].iloc[0]

    mydata = bygroup[ bygroup["ownership"] == owner ].copy()
    mydata["color"] = "not_highlighted"
    mydata.loc[mydata["group"] == group, "color"] = "highlighted"

    fig = px.line(mydata,
                  x="year",
                  y="electric_share_pct",
                  line_group="group",
                  color="color",
                  custom_data=["group"],
                  markers=True,
                  color_discrete_map={"highlighted": focus, "not_highlighted": context},
                  labels={"electric_share_pct": "Electric share (%)", "year": "Year"},
                  title=name + " is a " + group.lower() + " municipality (" + owner + ")")
    fig.update_traces(hovertemplate="<b>%{customdata[0]}</b><br>Year: %{x}<br>Share: %{y:.1f}%<extra></extra>")
    fig.update_traces(selector=dict(name="highlighted"), line_width=4)

    # the group name and the 2026 value at the end of each line
    last = mydata[ mydata["year"] == 2026 ].sort_values("electric_share_pct")
    gap = last["electric_share_pct"].max() * 0.07
    previous = -100
    for i, row in last.iterrows():
        textcolor = "grey"
        if row["color"] == "highlighted":
            textcolor = focus
        # keep labels that are close together from overlapping
        y = max(row["electric_share_pct"], previous + gap)
        previous = y
        fig.add_annotation(x=2026,
                           y=y,
                           text=row["group"] + " " + str(round(row["electric_share_pct"], 1)) + "%",
                           showarrow=False,
                           xanchor="left",
                           xshift=8,
                           font=dict(color=textcolor, size=13))
    fig.update_layout(showlegend=False, margin=dict(r=170))
    fig.update_xaxes(range=[2018, 2026.3])
    return fig


# ---------- (f) households vs businesses, clicked municipality and Denmark ----------
@app.callback(
    Output(component_id='owners', component_property='figure'),
    [
        Input(component_id='map', component_property='clickData')
    ]
)
def update_owners(clickData):
    code = clicked_code(clickData)

    municipality = data[ (data["code"] == code) & (data["ownership"] != "All owners") ]
    country = denmark[ denmark["ownership"] != "All owners" ]
    mydata = pd.concat([municipality, country])

    fig = px.line(mydata,
                  x="year",
                  y="electric_share_pct",
                  color="ownership",
                  line_dash="name",
                  markers=True,
                  color_discrete_map=owner_colors,
                  labels={"electric_share_pct": "Electric share (%)", "year": "Year",
                          "ownership": "Owner", "name": ""},
                  title="Households vs businesses: " + municipality["name"].iloc[0] + " and Denmark")
    fig.update_traces(hovertemplate="%{x}: %{y:.1f}%")
    return fig


# enter: http://localhost:8050
if __name__ == '__main__':
    app.run(debug=False, port=8050)
