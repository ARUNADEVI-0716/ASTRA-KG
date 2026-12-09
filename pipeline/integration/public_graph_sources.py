"""Field-level source adapters for the real-mission public snapshot."""

import csv
from datetime import date
import json
import re

from .graph_schema import stable_id

WIKIDATA_FIELDS = (
    "operating_agency", "launch_date", "end_date", "mission_type", "destination",
    "spacecraft", "launch_vehicle", "country", "official_website", "parent_astronomical_body",
    "state_of_use",
)
ISRO_FIELDS = ("mission_category", "launch_date", "launch_vehicle", "payloads",
               "spacecraft", "operational_status", "mission_outcome", "agency")
ISRO_PAGES = {
    "https://www.isro.gov.in/" + path for path in (
        "LaunchMissions.html", "PSLV_Launchers.html", "SpacecraftMissions.html",
        "ISRO_EN/PSLVC57_AdityaL1_PressRelease.html", "ISRO_EN/MarsOrbiterMissionSpacecraft.html",
    )
}
# The ESA CSV supplies identity keys only. Each value here is independently sourced.
ESA_REFERENCES = {
    "rosetta": ("Rosetta", "https://www.wikidata.org/wiki/Q48572", {"launch_date": "2004-03-02", "operating_agency": "European Space Agency"}),
    "mars-express": ("Mars Express", "https://science.nasa.gov/mission/mars-express/", {"launch_date": "2003-06-02", "destination": "Mars"}),
    "venus-express": ("Venus Express", "https://science.nasa.gov/mission/venus-express/", {"launch_date": "2005-11-09", "destination": "Venus"}),
    "exomars-tgo": ("ExoMars Trace Gas Orbiter", "https://science.nasa.gov/mission/tgo/", {"launch_date": "2016-03-14", "destination": "Mars"}),
    "gaia": ("Gaia", "https://science.nasa.gov/mission/gaia/", {"launch_date": "2013-12-19", "operating_agency": "European Space Agency"}),
    "bepicolombo": ("BepiColombo", "https://science.nasa.gov/mission/bepicolombo/", {"destination": "Mercury"}),
    "juice": ("Juice", "https://science.nasa.gov/mission/juice/", {"launch_date": "2023-04-14", "destination": "Jupiter system"}),
    "solar-orbiter": ("Solar Orbiter", "https://www.nasa.gov/news-release/solar-orbiter-launch-takes-solar-science-to-new-heights/", {"destination": "Sun", "launch_vehicle": "Atlas V"}),
    "sentinel-1a": ("Sentinel-1A", "https://www.wikidata.org/wiki/Q16054810", {}),
    "sentinel-1b": ("Sentinel-1B", "https://www.wikidata.org/wiki/Q23818223", {}),
    "sentinel-3a": ("Sentinel-3A", "https://ilrs.cddis.eosdis.nasa.gov/missions/satellite_missions/current_missions/sn3a_general.html", {}),
    "sentinel-3b": ("Sentinel-3B", "https://ilrs.cddis.eosdis.nasa.gov/missions/satellite_missions/current_missions/sn3a_general.html", {}),
    "smart-1": ("SMART-1", "https://science.nasa.gov/mission/smart-1/", {"destination": "Moon"}),
    "schiaparelli": ("Schiaparelli", "https://www.giss.nasa.gov/tools/mars24/help/landers.html", {"destination": "Mars"}),
    "rosalind-franklin": ("Rosalind Franklin", "https://science.nasa.gov/mission/tgo/", {"destination": "Mars"}),
}


def read_csv(directory, filename):
    with (directory / filename).open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def structured_values(row, field):
    return sorted({item["value"] for item in json.loads(row[field] or "[]") if item["value"]})


def launch_dates(values):
    # Keep the exported statement time. Supply a separate date view for M5.
    days = set()
    for value in values:
        day = value.removeprefix("+").split("T")[0]
        try:
            days.add(date.fromisoformat(day).isoformat())
        except ValueError:
            continue
    return sorted(days)


def wikidata_projection(row):
    identifier = row["wikidata_id"]
    url = f"https://www.wikidata.org/wiki/{identifier}"
    if not re.fullmatch(r"Q[1-9][0-9]*", identifier) or row["wikidata_source_url"] != url:
        raise ValueError("Unexpected Wikidata ID or record URL")
    names = structured_values(row, "mission_name")
    fields = {field: values for field in WIKIDATA_FIELDS if (values := structured_values(row, field))}
    if "launch_date" in fields:
        fields["launch_timestamp"] = fields.pop("launch_date")
        if days := launch_dates(fields["launch_timestamp"]):
            fields["launch_date"] = days
    if "end_date" in fields:
        fields["termination_timestamp"] = fields.pop("end_date")
        if days := launch_dates(fields["termination_timestamp"]):
            fields["mission_end_date"] = days
    return identifier, url, names, fields


def public_identity(source, record, mapping, original, label):
    existing = mapping.get(f"{source}:{record}")
    if existing and original.nodes[existing]["node_label"] == label:
        return existing
    return stable_id("astra-public", source, record)
