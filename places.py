"""
places.py — Ahmedabad Locations Catalog & Geo Distance Helpers.
"""

import math
from datetime import datetime

# Dictionary mapping area name -> (lat, lon, zone, landmark_hint)
AHMEDABAD_PLACES = {
    "Maninagar": (22.9962, 72.6003, "East", "Railway Station & Kankaria"),
    "Science City": (23.0736, 72.4998, "West", "Gujarat Science City"),
    "Prahlad Nagar": (23.0120, 72.5076, "West", "Corporate Road & Garden"),
    "Chandkheda": (23.1097, 72.5844, "North", "ONGC Circle & IOC Road"),
    "Bopal": (23.0338, 72.4631, "West", "South Bopal & Ring Road"),
    "Ashram Road": (23.0332, 72.5692, "Central", "Sabarmati Riverfront West"),
    "Paldi": (23.0135, 72.5625, "Central", "Paldi Cross Road & Tagore Hall"),
    "Thaltej": (23.0504, 72.5175, "West", "Thaltej Metro & SG Highway"),
    "Navrangpura": (23.0365, 72.5611, "Central", "University Area & HL College"),
    "Sola": (23.0738, 72.5236, "West", "Sola Civil Hospital & SG Highway"),
    "Satellite": (23.0258, 72.5186, "West", "Shivranjani & Jodhpur Cross Road"),
    "Sabarmati": (23.0757, 72.5880, "North", "Sabarmati Ashram & Station"),
    "Vastrapur": (23.0350, 72.5293, "West", "Vastrapur Lake & IIM Road"),
    "SG Highway": (23.0468, 72.5086, "West", "Pakwan & Iskcon Corridor"),
    "Gota": (23.1014, 72.5407, "North", "Gota Cross Road & SG Highway"),
    "Motera": (23.0977, 72.6003, "North", "Narendra Modi Stadium"),
    "Ranip": (23.0819, 72.5694, "North", "Ranip Bus Terminal"),
    "Naranpura": (23.0574, 72.5567, "West", "Naranpura Cross Road"),
    "Memnagar": (23.0493, 72.5364, "West", "Helmet Circle & Drive-In"),
    "Bodakdev": (23.0387, 72.5117, "West", "Judges Bungalow & Sindhu Bhavan"),
    "Ambawadi": (23.0227, 72.5469, "Central", "Polytechnic & Nehrunagar"),
    "C.G. Road": (23.0297, 72.5579, "Central", "Municipal Market & Swastik"),
    "Ellisbridge": (23.0249, 72.5707, "Central", "Victoria Garden & Town Hall"),
    "Law Garden": (23.0268, 72.5613, "Central", "Law Garden Night Market"),
    "Vejalpur": (23.0040, 72.5194, "South", "Jivraj Park & Vejalpur Road"),
    "Isanpur": (22.9765, 72.5937, "South", "Isanpur Cross Road & Narol"),
    "Kankaria": (23.0063, 72.6012, "East", "Kankaria Lakefront"),
    "Kalupur Station": (23.0269, 72.6009, "East", "Ahmedabad Junction Railway"),
    "Nikol": (23.0472, 72.6656, "East", "Nikol Gam & Ring Road"),
    "Naroda": (23.0736, 72.6512, "East", "Naroda Patiya & GIDC"),
    "Airport (AMD)": (23.0734, 72.6266, "North", "SVPI International Airport"),
    "Gandhinagar InfoCity": (23.1927, 72.6345, "North", "InfoCity & Gift Corridor"),
}

SORTED_PLACE_NAMES = tuple(sorted(AHMEDABAD_PLACES.keys()))

# Approximate Sabarmati River polyline: list of (lat, lon) points for the map backdrop
SABARMATI_RIVER = [
    (23.1450, 72.6150),
    (23.1200, 72.6020),
    (23.0980, 72.5940),
    (23.0780, 72.5870),
    (23.0600, 72.5780),
    (23.0420, 72.5730),
    (23.0260, 72.5740),
    (23.0120, 72.5715),
    (22.9960, 72.5640),
    (22.9750, 72.5530),
    (22.9550, 72.5440),
]

# Approximate SP Ring Road loop: list of (lat, lon) points for the map backdrop
RING_ROAD_LOOP = [
    (23.1220, 72.5450),
    (23.1050, 72.4950),
    (23.0650, 72.4630),
    (23.0150, 72.4600),
    (22.9750, 72.4950),
    (22.9620, 72.5550),
    (22.9700, 72.6250),
    (23.0120, 72.6700),
    (23.0680, 72.6680),
    (23.1080, 72.6350),
    (23.1220, 72.5450),
]

EARTH_RADIUS_KM = 6371.0
ROAD_FACTOR = 1.12


def get_place_coords(name: str) -> tuple:
    """Return (lat, lon) tuple for a known Ahmedabad location."""
    cleaned = name.strip()
    if cleaned in AHMEDABAD_PLACES:
        lat, lon, _zone, _hint = AHMEDABAD_PLACES[cleaned]
        return (lat, lon)
    for place_name, info in AHMEDABAD_PLACES.items():
        if place_name.lower() == cleaned.lower():
            return (info[0], info[1])
    raise KeyError(f"Unknown location: '{cleaned}'")


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float,
                 road_factor: float = ROAD_FACTOR) -> float:
    """Calculate road-adjusted distance (km) between two coordinates using Haversine formula."""
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)

    a = (math.sin(dphi / 2.0) ** 2
         + math.cos(phi1) * math.cos(phi2) * (math.sin(dlambda / 2.0) ** 2))
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))
    return round(EARTH_RADIUS_KM * c * road_factor, 2)


def compute_shared_route_km(driver_start: tuple, rider_start: tuple,
                            rider_end: tuple, driver_end: tuple) -> float:
    """
    Estimate the shorter shared route distance for picking up and dropping off a rider.
    Compares:
    1) D_start -> R_start -> R_end -> D_end
    2) D_start -> R_start -> D_end -> R_end
    """
    order_a = (
        haversine_km(*driver_start, *rider_start)
        + haversine_km(*rider_start, *rider_end)
        + haversine_km(*rider_end, *driver_end)
    )
    order_b = (
        haversine_km(*driver_start, *rider_start)
        + haversine_km(*rider_start, *driver_end)
        + haversine_km(*driver_end, *rider_end)
    )
    return round(min(order_a, order_b), 2)


def parse_time_to_minutes(time_str: str) -> int:
    """Convert 'HH:MM' string into minutes since midnight."""
    dt = datetime.strptime(time_str.strip(), "%H:%M")
    return dt.hour * 60 + dt.minute


def time_diff_minutes(time_a: str, time_b: str) -> int:
    """Return absolute departure difference in minutes."""
    return abs(parse_time_to_minutes(time_a) - parse_time_to_minutes(time_b))
