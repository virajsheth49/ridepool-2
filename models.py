"""
models.py — OOP Domain Models, Fare/CO2 Calculations & Custom Exceptions.
"""

from abc import ABC, abstractmethod
from places import haversine_km

# Pricing & environmental constants
RATE_PER_KM = 8.0          # INR per km
CO2_KG_PER_KM = 0.12       # kg CO2 saved per km avoided
SHARE_DISCOUNT = 0.30      # 30% discount for sharing a ride


# ---------------------------------------------------------------------------
# Custom Exceptions
# ---------------------------------------------------------------------------
class RidePoolError(Exception):
    """Base exception for all RidePool domain errors."""


class ValidationError(RidePoolError):
    """Raised when user input fails validation rules."""


class SeatUnavailableError(RidePoolError):
    """Raised when a driver has insufficient remaining seats."""


class DuplicatePlateError(RidePoolError):
    """Raised when registering a vehicle plate that already exists."""


# ---------------------------------------------------------------------------
# Abstract Base Class & Models (Driver, RideRequest)
# ---------------------------------------------------------------------------
class Participant(ABC):
    """Abstract base class shared by Driver and RideRequest."""

    def __init__(self, record_id: str, name: str, start_place: str, end_place: str,
                 start_lat: float, start_lon: float, end_lat: float, end_lon: float,
                 departure_time: str):
        if not name or not name.strip():
            raise ValidationError("Name cannot be empty.")
        if start_place.strip().lower() == end_place.strip().lower():
            raise ValidationError("Start location and destination must be different.")

        self.record_id = record_id
        self.name = name.strip()
        self.start_place = start_place.strip()
        self.end_place = end_place.strip()
        self.start_lat = float(start_lat)
        self.start_lon = float(start_lon)
        self.end_lat = float(end_lat)
        self.end_lon = float(end_lon)
        self.departure_time = departure_time.strip()
        self.solo_km = haversine_km(self.start_lat, self.start_lon, self.end_lat, self.end_lon)

    @property
    def route_label(self) -> str:
        return f"{self.start_place} → {self.end_place}"

    @abstractmethod
    def get_summary(self) -> str:
        """Return a readable summary line."""


class Driver(Participant):
    """Driver offering a carpool ride."""

    def __init__(self, driver_id: str, name: str, car_name: str, plate: str,
                 start_place: str, end_place: str,
                 start_lat: float, start_lon: float, end_lat: float, end_lon: float,
                 departure_time: str, total_seats: int, seats_left: int = None,
                 solo_km: float = None):
        super().__init__(driver_id, name, start_place, end_place,
                         start_lat, start_lon, end_lat, end_lon, departure_time)
        if total_seats < 1 or total_seats > 6:
            raise ValidationError("Empty seats must be between 1 and 6.")
        self.driver_id = driver_id
        self.car_name = car_name.strip() or "Sedan"
        self.plate = plate.strip().upper()
        if not self.plate:
            raise ValidationError("Number plate is required.")
        self.total_seats = int(total_seats)
        self.seats_left = int(total_seats if seats_left is None else seats_left)
        if solo_km is not None:
            self.solo_km = float(solo_km)

    def get_summary(self) -> str:
        return (f"Driver {self.name} • {self.car_name} ({self.plate}) | "
                f"{self.route_label} @ {self.departure_time} | "
                f"{self.seats_left}/{self.total_seats} seats free")


class RideRequest(Participant):
    """Rider requesting a shared ride."""

    def __init__(self, request_id: str, rider_name: str, seats_needed: int,
                 start_place: str, end_place: str,
                 start_lat: float, start_lon: float, end_lat: float, end_lon: float,
                 departure_time: str, solo_km: float = None):
        super().__init__(request_id, rider_name, start_place, end_place,
                         start_lat, start_lon, end_lat, end_lon, departure_time)
        if seats_needed < 1 or seats_needed > 6:
            raise ValidationError("Seats needed must be between 1 and 6.")
        self.request_id = request_id
        self.rider_name = self.name
        self.seats_needed = int(seats_needed)
        if solo_km is not None:
            self.solo_km = float(solo_km)

    def get_summary(self) -> str:
        return f"Rider {self.rider_name} ({self.seats_needed} seat(s)) | {self.route_label} @ {self.departure_time}"


# ---------------------------------------------------------------------------
# Fare, Savings & Summary Helpers
# ---------------------------------------------------------------------------
def calculate_trip_economics(driver_solo_km: float, rider_solo_km: float,
                             shared_route_km: float, seats_needed: int = 1,
                             rate_per_km: float = RATE_PER_KM,
                             co2_factor: float = CO2_KG_PER_KM,
                             discount: float = SHARE_DISCOUNT) -> dict:
    """Calculate detour, distance saved, CO2 reduced, and rider solo vs. sharing fare."""
    detour_km = max(0.0, shared_route_km - driver_solo_km)
    detour_pct = (detour_km / driver_solo_km * 100.0) if driver_solo_km > 0 else 0.0
    saved_km = max(0.0, (driver_solo_km + rider_solo_km) - shared_route_km)
    money_saved = float(round(max(0.0, saved_km * rate_per_km)))
    co2_saved = round(saved_km * co2_factor, 2)

    rider_cost_before = float(round(max(0.0, rider_solo_km * rate_per_km * seats_needed)))
    rider_cost_after = float(round(max(0.0, rider_cost_before * (1.0 - discount))))
    rider_profit = float(round(max(0.0, rider_cost_before - rider_cost_after)))

    return {
        "shared_km": round(shared_route_km, 2),
        "detour_km": round(detour_km, 2),
        "detour_pct": round(detour_pct, 1),
        "saved_km": round(saved_km, 2),
        "money_saved": money_saved,
        "co2_saved": co2_saved,
        "rider_cost_before": rider_cost_before,
        "rider_cost_after": rider_cost_after,
        "rider_profit": rider_profit,
    }


def summarize_metrics(requests: list, statuses=None) -> dict:
    """Sum distance, fare, and CO2 totals across requests matching the given statuses."""
    allowed = set(statuses) if statuses else {"Accepted"}
    selected = [r for r in requests if r["status"] in allowed]

    rider_solo_km = sum(float(r.get("solo_km", 0.0) or 0.0) for r in selected)
    shared_km = sum(float(r.get("shared_km", 0.0) or 0.0) for r in selected)
    saved_km = sum(float(r.get("saved_km", 0.0) or 0.0) for r in selected)
    money_saved = sum(float(r.get("money_saved", 0.0) or 0.0) for r in selected)
    co2_saved = sum(float(r.get("co2_saved", 0.0) or 0.0) for r in selected)
    rider_profit = sum(float(r.get("rider_profit", 0.0) or 0.0) for r in selected)
    driver_earning = sum(float(r.get("rider_cost_after", 0.0) or 0.0) for r in selected)

    return {
        "count": len(selected),
        "rider_solo_km": round(rider_solo_km, 2),
        "shared_km": round(shared_km, 2),
        "saved_km": round(saved_km, 2),
        "money_saved": round(money_saved, 2),
        "co2_saved": round(co2_saved, 2),
        "rider_profit": round(rider_profit, 2),
        "driver_earning": round(driver_earning, 2),
    }
