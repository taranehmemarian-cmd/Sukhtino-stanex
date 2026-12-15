import csv
from pathlib import Path

from .database import get_connection

BASE_DIR = Path(__file__).resolve().parent.parent
CSV_PATH = BASE_DIR / "data" / "stations.csv"


def import_stations():

    if not CSV_PATH.exists():
        print("Dataset file not found!")
        return

    connection = get_connection()
    cursor = connection.cursor()

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS stations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            station_id TEXT UNIQUE,
            station_name TEXT NOT NULL,
            city_or_district TEXT,
            county TEXT,
            address_or_location_code TEXT,
            fuel_types TEXT,
            phone TEXT,
            verification_status TEXT,
            source TEXT
        )
    """)

    with open(CSV_PATH, "r", encoding="utf-8-sig", newline="") as file:

        reader = csv.DictReader(file)

        for row in reader:
            cursor.execute("""
                INSERT OR IGNORE INTO stations (
                    station_id,
                    station_name,
                    city_or_district,
                    county,
                    address_or_location_code,
                    fuel_types,
                    phone,
                    verification_status,
                    source
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                row["station_id"],
                row["station_name"],
                row["city_or_district"],
                row["county"],
                row["address_or_location_code"],
                row["fuel_types"],
                row["phone"],
                row["verification_status"],
                row["source"]
            ))

    connection.commit()

    cursor.execute("SELECT COUNT(*) FROM stations")
    count = cursor.fetchone()[0]

    connection.close()

    print(f"Stations imported successfully: {count}")


if __name__ == "__main__":
    import_stations()