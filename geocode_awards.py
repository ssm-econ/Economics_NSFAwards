import time
import sqlite3
import requests
import pandas as pd
from datetime import datetime

DB_PATH = "awards.db"
SLEEP_SECONDS = 0.25  # be polite with rate limits

def canonical_address(row):
    parts = []
    if row["OrganizationStreet"]:
        parts.append(row["OrganizationStreet"])
    city_state_zip = " ".join([p for p in [row["OrganizationCity"], row["OrganizationState"], row["OrganizationZip"]] if p])
    if city_state_zip:
        parts.append(city_state_zip)
    return ", ".join(parts).strip()

def census_geocode(address):
    """
    Returns (lat, lon, confidence_label) or (None, None, None)
    """
    url = "https://geocoding.geo.census.gov/geocoder/locations/onelineaddress"
    params = {
        "address": address,
        "benchmark": "Public_AR_Current",
        "format": "json"
    }
    r = requests.get(url, params=params, timeout=20)
    r.raise_for_status()
    data = r.json()

    matches = data.get("result", {}).get("addressMatches", [])
    if not matches:
        return None, None, None

    best = matches[0]
    coords = best.get("coordinates", {})
    lat = coords.get("y")
    lon = coords.get("x")
    # Census doesn't give a simple "confidence"; we can store match score-ish info.
    # Some responses include "matchType"; storing that is useful.
    confidence = best.get("matchType") or "match"
    return lat, lon, confidence

def main():
    conn = sqlite3.connect(DB_PATH)

    try:
        df = pd.read_sql_query(
            """
            SELECT
              AwardNumber,
              OrganizationStreet,
              OrganizationCity,
              OrganizationState,
              OrganizationZip,
              latitude,
              longitude
            FROM Awards
            """,
            conn
        )

        # Only geocode rows that do not already have coordinates
        df["addr"] = df.apply(canonical_address, axis=1)
        df = df[df["addr"].notna() & (df["addr"] != "")]
        df_need = df[df["latitude"].isna() | df["longitude"].isna()].copy()

        # Dedupe addresses
        unique_addrs = df_need["addr"].drop_duplicates().tolist()
        print(f"Need geocoding for {len(df_need)} rows, {len(unique_addrs)} unique addresses.")

        # Geocode and update
        now = datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")
        cur = conn.cursor()

        for i, addr in enumerate(unique_addrs, start=1):
            try:
                lat, lon, conf = census_geocode(addr)
            except Exception as e:
                lat, lon, conf = None, None, f"error:{type(e).__name__}"
            if lat is not None and lon is not None:
                cur.execute(
                    """
                    UPDATE Awards
                    SET latitude = ?, longitude = ?, geo_confidence = ?, geocoded_at = ?
                    WHERE (OrganizationStreet || ', ' || OrganizationCity || ' ' || OrganizationState || ' ' || OrganizationZip) = ?
                       OR (OrganizationStreet || ', ' || OrganizationCity || ' ' || OrganizationState) = ?
                       OR (OrganizationCity || ' ' || OrganizationState || ' ' || OrganizationZip) = ?
                       OR (OrganizationCity || ' ' || OrganizationState) = ?
                    """,
                    (lat, lon, conf, now, addr, addr, addr, addr)
                )
            else:
                # Store that it failed (optional)
                cur.execute(
                    """
                    UPDATE Awards
                    SET geo_confidence = ?, geocoded_at = ?
                    WHERE (latitude IS NULL OR longitude IS NULL) AND (
                        (OrganizationStreet || ', ' || OrganizationCity || ' ' || OrganizationState || ' ' || OrganizationZip) = ?
                        OR (OrganizationStreet || ', ' || OrganizationCity || ' ' || OrganizationState) = ?
                        OR (OrganizationCity || ' ' || OrganizationState || ' ' || OrganizationZip) = ?
                        OR (OrganizationCity || ' ' || OrganizationState) = ?
                    )
                    """,
                    (conf, now, addr, addr, addr, addr)
                )

            if i % 50 == 0:
                conn.commit()
                print(f"Geocoded {i}/{len(unique_addrs)}")

            time.sleep(SLEEP_SECONDS)

        conn.commit()
        print("Done.")
    finally:
        conn.close()

if __name__ == "__main__":
    main()
