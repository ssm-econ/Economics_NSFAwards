import sqlite3
import pandas as pd
import streamlit as st
import matplotlib.pyplot as plt
import pydeck as pdk

st.set_page_config(page_title="Awards Dashboard", layout="wide")

DB_PATH = "awards.db"   # put awards.db next to app.py (or set full path)

@st.cache_data
def load_df(query, params=None):
    conn = sqlite3.connect(DB_PATH)
    try:
        df = pd.read_sql_query(query, conn, params=params or [])
        return df
    finally:
        conn.close()

st.title("NSF Awards Dashboard")

# Sidebar filters
st.sidebar.header("Filters")

states = load_df('SELECT DISTINCT "State" AS State FROM Awards WHERE "State" IS NOT NULL ORDER BY State;')["State"].tolist()
state_sel = st.sidebar.multiselect("State", states, default=states[:5] if states else [])

date_minmax = load_df('SELECT MIN("StartDate") AS min_d, MAX("StartDate") AS max_d FROM Awards;')
min_d = date_minmax.loc[0, "min_d"]
max_d = date_minmax.loc[0, "max_d"]

start_range = st.sidebar.text_input("StartDate from (YYYY-MM-DD)", min_d or "")
end_range   = st.sidebar.text_input("StartDate to (YYYY-MM-DD)", max_d or "")

where = []
params = []

if state_sel:
    where.append('"State" IN (' + ",".join(["?"] * len(state_sel)) + ")")
    params.extend(state_sel)

if start_range:
    where.append('"StartDate" >= ?')
    params.append(start_range)

if end_range:
    where.append('"StartDate" <= ?')
    params.append(end_range)

where_sql = ("WHERE " + " AND ".join(where)) if where else ""

# KPI row
kpi = load_df(
    f'''
    SELECT
      COUNT(*) AS n_awards,
      SUM("AwardedAmountToDate") AS total_awarded,
      AVG("AwardedAmountToDate") AS avg_award
    FROM Awards
    {where_sql};
    ''',
    params=params
)

c1, c2, c3 = st.columns(3)
c1.metric("Awards", int(kpi.loc[0, "n_awards"] or 0))
c2.metric("Total Awarded ($)", f'{(kpi.loc[0, "total_awarded"] or 0):,.0f}')
c3.metric("Avg Award ($)", f'{(kpi.loc[0, "avg_award"] or 0):,.0f}')

st.divider()

# Table preview
st.subheader("Filtered rows")
df = load_df(
    f'''
    SELECT
      "AwardNumber","Title","StartDate","EndDate","State",
      "Organization","PrincipalInvestigator","AwardedAmountToDate"
    FROM Awards
    {where_sql}
    ORDER BY "StartDate" DESC
    LIMIT 500;
    ''',
    params=params
)
st.dataframe(df, use_container_width=True)

# Chart 1: Awards by state (top 15)
st.subheader("Awards by State (Top 15)")
by_state = load_df(
    f'''
    SELECT "State", COUNT(*) AS n
    FROM Awards
    {where_sql}
    GROUP BY "State"
    ORDER BY n DESC
    LIMIT 15;
    ''',
    params=params
)

fig = plt.figure()
plt.bar(by_state["State"], by_state["n"])
plt.xticks(rotation=45, ha="right")
plt.ylabel("Count")
st.pyplot(fig, clear_figure=True)

# Chart 2: Total dollars by year (StartDate)
st.subheader("Total Awarded by Start Year")
by_year = load_df(
    f'''
    SELECT SUBSTR("StartDate", 1, 4) AS year,
           SUM("AwardedAmountToDate") AS total
    FROM Awards
    {where_sql}
    GROUP BY year
    ORDER BY year;
    ''',
    params=params
).dropna()

fig2 = plt.figure()
plt.plot(by_year["year"], by_year["total"]/1000000, marker="o")
plt.xticks(rotation=45, ha="right")
plt.ylabel("Total Funding Awarded (Mn. $)")
st.pyplot(fig2, clear_figure=True)

df = load_df(
    f'''
    SELECT latitude, longitude, AwardedAmountToDate
    FROM Awards
    WHERE latitude IS NOT NULL AND longitude IS NOT NULL;
    ''').dropna()
    
layer = pdk.Layer(
    "HexagonLayer",
    data=df,
    get_position=["longitude", "latitude"],
    radius=20000,          # meters; tune
    elevation_scale=50,    # tune
    elevation_range=[0, 3000],
    pickable=True,
    extruded=True,
)

view_state = pdk.ViewState(
    latitude=float(df["latitude"].mean()),
    longitude=float(df["longitude"].mean()),
    zoom=3
)

st.pydeck_chart(pdk.Deck(layers=[layer], initial_view_state=view_state))

