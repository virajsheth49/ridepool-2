"""
matcher.py — RidePool Matching Engine connecting OOP models, Data Structures, and SQLite DBMS.

Data structures used:
- DriverBST: time-window pruning (±max_time_diff minutes)
- MatchPriorityQueue (Min-Heap): ranks drivers by detour %, time diff, and distance saved
- MatchQueue (FIFO Queue): bulk accept & re-check unmatched requests
- RideLinkedList (Singly Linked List): ordered passenger stops per driver
- PlateHashTable (Chaining): O(1) driver lookup by car number plate
"""

from data_structures import (
    DriverBST,
    MatchPriorityQueue,
    MatchQueue,
    PlateHashTable,
    RideLinkedList,
)
from database import (
    db_transaction,
    delete_driver,
    delete_request,
    fetch_all_drivers,
    fetch_all_requests,
    fetch_rejected_pairs,
    get_settings,
    log_audit,
    next_id,
)
from models import (
    Driver,
    DuplicatePlateError,
    RATE_PER_KM,
    RideRequest,
    SeatUnavailableError,
    ValidationError,
    calculate_trip_economics,
    summarize_metrics,
)
from places import (
    compute_shared_route_km,
    get_place_coords,
    parse_time_to_minutes,
    time_diff_minutes,
)


def build_runtime_indexes(conn) -> dict:
    """Build BST, Hash Table, and per-driver Linked Lists from SQLite rows."""
    drivers = fetch_all_drivers(conn)
    requests = fetch_all_requests(conn)

    bst = DriverBST()
    hash_table = PlateHashTable(capacity=11)
    driver_stops = {}

    for d in drivers:
        bst.insert(parse_time_to_minutes(d["departure_time"]), d)
        hash_table.insert(d["plate"], d)
        driver_stops[d["driver_id"]] = RideLinkedList()

    for r in requests:
        if r["driver_id"] in driver_stops and r["status"] in ("Accepted", "Waiting"):
            driver_stops[r["driver_id"]].insert_end(r)

    return {
        "bst": bst,
        "hash_table": hash_table,
        "driver_stops": driver_stops,
    }


def _find_best_driver_match(rider_row: dict, bst: DriverBST, rejected_pairs: set,
                            max_detour_pct: int, max_time_diff: int) -> tuple:
    """
    Find the best compatible driver using DriverBST range search + Min-Heap Priority Queue.
    Returns (best_match_dict_or_None, reason_str, candidate_count).
    """
    req_min = parse_time_to_minutes(rider_row["departure_time"])
    candidates = bst.range_search(req_min - max_time_diff, req_min + max_time_diff)
    if not candidates:
        return (
            None,
            f"No driver leaves within {max_time_diff} mins of {rider_row['departure_time']}.",
            0,
        )

    pq = MatchPriorityQueue()
    rejected_count = 0
    no_seat_count = 0

    for d in candidates:
        if (rider_row["request_id"], d["driver_id"]) in rejected_pairs:
            rejected_count += 1
            continue
        if int(d["seats_left"]) < int(rider_row["seats_needed"]):
            no_seat_count += 1
            continue

        shared_km = compute_shared_route_km(
            (d["start_lat"], d["start_lon"]),
            (rider_row["start_lat"], rider_row["start_lon"]),
            (rider_row["end_lat"], rider_row["end_lon"]),
            (d["end_lat"], d["end_lon"]),
        )
        econ = calculate_trip_economics(
            driver_solo_km=float(d["solo_km"]),
            rider_solo_km=float(rider_row["solo_km"]),
            shared_route_km=shared_km,
            seats_needed=int(rider_row["seats_needed"]),
        )
        if econ["detour_pct"] <= float(max_detour_pct):
            tdiff = time_diff_minutes(d["departure_time"], rider_row["departure_time"])
            priority = (econ["detour_pct"], tdiff, -econ["saved_km"], d["driver_id"])
            pq.insert(priority, {
                "driver": d,
                "time_diff": tdiff,
                **econ,
            })

    total_candidates = pq.size()
    best = pq.extract_min()
    if best is None:
        if rejected_count == len(candidates):
            msg = "All nearby drivers declined this ride."
        elif no_seat_count > 0 and rejected_count + no_seat_count == len(candidates):
            msg = "Nearby drivers have no seats available."
        else:
            msg = f"No driver matches within {max_detour_pct}% extra detour."
        return None, msg, 0

    _prio, match_info = best
    return match_info, "", total_candidates


def seed_demo_data(conn) -> None:
    """Reset the database to the default RidePool demo dataset (3 drivers, 4 requests)."""
    with db_transaction(conn):
        conn.execute("DELETE FROM rejected_pairs")
        conn.execute("DELETE FROM ride_requests")
        conn.execute("DELETE FROM drivers")
        conn.execute("UPDATE settings SET max_detour_pct = 30, max_time_diff = 25 WHERE id = 1")

        demo_drivers = [
            ("D1", "Rajesh Patel", "Maruti Suzuki Dzire", "GJ-01-AB-1234", "Maninagar", "Science City", "08:30", 3),
            ("D2", "Priya Shah", "Hyundai i20", "GJ-01-CD-5678", "Prahlad Nagar", "Chandkheda", "09:00", 2),
            ("D3", "Amit Desai", "Honda Amaze", "GJ-01-EF-9012", "Bopal", "Ashram Road", "09:15", 2),
        ]
        for did, name, car, plate, start, end, dep, seats in demo_drivers:
            slat, slon = get_place_coords(start)
            elat, elon = get_place_coords(end)
            obj = Driver(did, name, car, plate, start, end, slat, slon, elat, elon, dep, seats)
            conn.execute("""
                INSERT INTO drivers (
                    driver_id, name, car_name, plate, start_place, end_place,
                    start_lat, start_lon, end_lat, end_lon, departure_time,
                    total_seats, seats_left, solo_km
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                obj.driver_id, obj.name, obj.car_name, obj.plate,
                obj.start_place, obj.end_place, obj.start_lat, obj.start_lon,
                obj.end_lat, obj.end_lon, obj.departure_time,
                obj.total_seats, obj.seats_left, obj.solo_km,
            ))

        demo_riders = [
            ("R1", "Ananya Iyer", 1, "Paldi", "Thaltej", "08:35"),
            ("R2", "Rohan Kulkarni", 1, "Navrangpura", "Sola", "08:40"),
            ("R3", "Meera Nair", 1, "Satellite", "Sabarmati", "09:05"),
            ("R4", "Diya Kapoor", 1, "Vastrapur", "Maninagar", "11:30"),
        ]
        settings = get_settings(conn)
        drivers = fetch_all_drivers(conn)
        bst = DriverBST()
        for d in drivers:
            bst.insert(parse_time_to_minutes(d["departure_time"]), d)

        for rid, name, seats, start, end, dep in demo_riders:
            slat, slon = get_place_coords(start)
            elat, elon = get_place_coords(end)
            r_obj = RideRequest(rid, name, seats, start, end, slat, slon, elat, elon, dep)
            stub = {
                "request_id": rid,
                "rider_name": name,
                "seats_needed": seats,
                "start_lat": slat,
                "start_lon": slon,
                "end_lat": elat,
                "end_lon": elon,
                "departure_time": dep,
                "solo_km": r_obj.solo_km,
            }
            match, reason, _cnt = _find_best_driver_match(
                stub, bst, set(), settings["max_detour_pct"], settings["max_time_diff"],
            )
            if match:
                drv = match["driver"]
                status = "Accepted" if rid == "R1" else "Waiting"
                conn.execute("""
                    INSERT INTO ride_requests (
                        request_id, rider_name, seats_needed, start_place, end_place,
                        start_lat, start_lon, end_lat, end_lon, departure_time,
                        solo_km, status, driver_id, shared_km, detour_km, detour_pct,
                        saved_km, money_saved, co2_saved, rider_cost_before,
                        rider_cost_after, rider_profit, note
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    rid, name, seats, start, end, slat, slon, elat, elon, dep,
                    r_obj.solo_km, status, drv["driver_id"], match["shared_km"],
                    match["detour_km"], match["detour_pct"], match["saved_km"],
                    match["money_saved"], match["co2_saved"], match["rider_cost_before"],
                    match["rider_cost_after"], match["rider_profit"],
                    f"Matched with {drv['name']} ({drv['plate']}).",
                ))
                if status == "Accepted":
                    conn.execute(
                        "UPDATE drivers SET seats_left = seats_left - ? WHERE driver_id = ?",
                        (seats, drv["driver_id"]),
                    )
                    for d in drivers:
                        if d["driver_id"] == drv["driver_id"]:
                            d["seats_left"] -= seats
            else:
                conn.execute("""
                    INSERT INTO ride_requests (
                        request_id, rider_name, seats_needed, start_place, end_place,
                        start_lat, start_lon, end_lat, end_lon, departure_time,
                        solo_km, status, driver_id, note
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'No Match', NULL, ?)
                """, (rid, name, seats, start, end, slat, slon, elat, elon, dep, r_obj.solo_km, reason))

        log_audit(conn, "SEED_DATA", "DEMO", "Seeded 3 drivers and 4 ride requests (RidePool demo).")


def clear_all_data(conn) -> None:
    with db_transaction(conn):
        conn.execute("DELETE FROM rejected_pairs")
        conn.execute("DELETE FROM ride_requests")
        conn.execute("DELETE FROM drivers")
        log_audit(conn, "CLEAR_ALL", "", "Cleared all drivers and ride requests.")


def add_driver(conn, name: str, car_name: str, plate: str, start_place: str,
               end_place: str, departure_time: str, total_seats: int) -> Driver:
    """Validate and register a new driver offer; check duplicate plate using PlateHashTable."""
    slat, slon = get_place_coords(start_place)
    elat, elon = get_place_coords(end_place)
    existing_ht = build_runtime_indexes(conn)["hash_table"]
    found, _slot = existing_ht.lookup(plate)
    if found is not None:
        raise DuplicatePlateError(f"Number plate '{plate.upper()}' is already registered ({found['name']}).")

    did = next_id(conn, "drivers", "driver_id", "D")
    driver = Driver(did, name, car_name, plate, start_place, end_place,
                    slat, slon, elat, elon, departure_time, total_seats)

    with db_transaction(conn):
        conn.execute("""
            INSERT INTO drivers (
                driver_id, name, car_name, plate, start_place, end_place,
                start_lat, start_lon, end_lat, end_lon, departure_time,
                total_seats, seats_left, solo_km
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            driver.driver_id, driver.name, driver.car_name, driver.plate,
            driver.start_place, driver.end_place, driver.start_lat, driver.start_lon,
            driver.end_lat, driver.end_lon, driver.departure_time,
            driver.total_seats, driver.seats_left, driver.solo_km,
        ))
    return driver


def add_request(conn, rider_name: str, start_place: str, end_place: str,
                departure_time: str, seats_needed: int) -> dict:
    """Create a ride request and match it with the best driver via BST + Min-Heap PQ."""
    slat, slon = get_place_coords(start_place)
    elat, elon = get_place_coords(end_place)
    rid = next_id(conn, "ride_requests", "request_id", "R")
    req = RideRequest(rid, rider_name, seats_needed, start_place, end_place,
                      slat, slon, elat, elon, departure_time)

    settings = get_settings(conn)
    drivers = fetch_all_drivers(conn)
    bst = DriverBST()
    for d in drivers:
        bst.insert(parse_time_to_minutes(d["departure_time"]), d)

    stub = {
        "request_id": rid,
        "rider_name": req.rider_name,
        "seats_needed": req.seats_needed,
        "start_lat": slat,
        "start_lon": slon,
        "end_lat": elat,
        "end_lon": elon,
        "departure_time": req.departure_time,
        "solo_km": req.solo_km,
    }
    match, reason, candidates = _find_best_driver_match(
        stub, bst, set(), settings["max_detour_pct"], settings["max_time_diff"],
    )

    with db_transaction(conn):
        if match:
            drv = match["driver"]
            note = f"Matched with {drv['name']} ({drv['plate']}) — waiting for reply."
            conn.execute("""
                INSERT INTO ride_requests (
                    request_id, rider_name, seats_needed, start_place, end_place,
                    start_lat, start_lon, end_lat, end_lon, departure_time,
                    solo_km, status, driver_id, shared_km, detour_km, detour_pct,
                    saved_km, money_saved, co2_saved, rider_cost_before,
                    rider_cost_after, rider_profit, note
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'Waiting', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                rid, req.rider_name, req.seats_needed, req.start_place, req.end_place,
                slat, slon, elat, elon, req.departure_time, req.solo_km, drv["driver_id"],
                match["shared_km"], match["detour_km"], match["detour_pct"],
                match["saved_km"], match["money_saved"], match["co2_saved"],
                match["rider_cost_before"], match["rider_cost_after"], match["rider_profit"], note,
            ))
            log_audit(conn, "ADD_REQUEST", rid,
                      f"{req.rider_name} ({req.start_place} → {req.end_place}) matched with {drv['name']}.")
            return {"request_id": rid, "status": "Waiting", "driver": drv["name"], "candidates": candidates}
        else:
            conn.execute("""
                INSERT INTO ride_requests (
                    request_id, rider_name, seats_needed, start_place, end_place,
                    start_lat, start_lon, end_lat, end_lon, departure_time,
                    solo_km, status, driver_id, note
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'No Match', NULL, ?)
            """, (
                rid, req.rider_name, req.seats_needed, req.start_place, req.end_place,
                slat, slon, elat, elon, req.departure_time, req.solo_km, reason,
            ))
            log_audit(conn, "ADD_REQUEST", rid,
                      f"{req.rider_name} ({req.start_place} → {req.end_place}) — No Match: {reason}")
            return {"request_id": rid, "status": "No Match", "reason": reason, "candidates": 0}


def accept_request(conn, request_id: str) -> str:
    """Accept a Waiting ride request atomically with SAVEPOINT & seat check."""
    row = conn.execute("SELECT * FROM ride_requests WHERE request_id = ?", (request_id,)).fetchone()
    if row is None:
        raise ValidationError(f"Request {request_id} not found.")
    if row["status"] != "Waiting" or not row["driver_id"]:
        raise ValidationError("Only Waiting requests with an assigned driver can be accepted.")

    drv = conn.execute("SELECT * FROM drivers WHERE driver_id = ?", (row["driver_id"],)).fetchone()
    if drv is None or int(drv["seats_left"]) < int(row["seats_needed"]):
        raise SeatUnavailableError("Driver does not have enough free seats left.")

    with db_transaction(conn):
        conn.execute("SAVEPOINT sp_accept")
        conn.execute(
            "UPDATE drivers SET seats_left = seats_left - ? WHERE driver_id = ?",
            (row["seats_needed"], row["driver_id"]),
        )
        conn.execute(
            "UPDATE ride_requests SET status = 'Accepted', note = ? WHERE request_id = ?",
            (f"Confirmed with {drv['name']} ({drv['plate']}).", request_id),
        )
        conn.execute("RELEASE SAVEPOINT sp_accept")

    return f"Accepted {row['rider_name']} with {drv['name']}!"


def accept_all_waiting(conn) -> tuple:
    """Bulk accept waiting requests in FIFO order using MatchQueue."""
    waiting = conn.execute(
        "SELECT request_id FROM ride_requests WHERE status = 'Waiting' AND driver_id IS NOT NULL ORDER BY request_id ASC"
    ).fetchall()
    if not waiting:
        return 0, 0

    q = MatchQueue()
    for r in waiting:
        q.enqueue(r["request_id"])

    accepted, skipped = 0, 0
    while not q.is_empty():
        rid = q.dequeue()
        try:
            accept_request(conn, rid)
            accepted += 1
        except (SeatUnavailableError, ValidationError):
            skipped += 1
    return accepted, skipped


def reject_request(conn, request_id: str) -> str:
    """Reject a Waiting request and try auto-reassigning to the next best driver."""
    row = conn.execute("SELECT * FROM ride_requests WHERE request_id = ?", (request_id,)).fetchone()
    if row is None or not row["driver_id"]:
        raise ValidationError("Request has no assigned driver to reject.")

    settings = get_settings(conn)
    with db_transaction(conn):
        old_driver_id = row["driver_id"]
        conn.execute(
            "INSERT OR IGNORE INTO rejected_pairs (request_id, driver_id) VALUES (?, ?)",
            (request_id, old_driver_id),
        )
        conn.execute(
            "UPDATE ride_requests SET status = 'Rejected', note = ? WHERE request_id = ?",
            (f"Declined by driver {old_driver_id}. Searching alternatives...", request_id),
        )

        rejected_pairs = fetch_rejected_pairs(conn)
        drivers = fetch_all_drivers(conn)
        bst = DriverBST()
        for d in drivers:
            bst.insert(parse_time_to_minutes(d["departure_time"]), d)

        match, reason, _cnt = _find_best_driver_match(
            dict(row), bst, rejected_pairs, settings["max_detour_pct"], settings["max_time_diff"],
        )
        if match:
            drv = match["driver"]
            conn.execute("""
                UPDATE ride_requests
                SET status = 'Waiting', driver_id = ?, shared_km = ?, detour_km = ?,
                    detour_pct = ?, saved_km = ?, money_saved = ?, co2_saved = ?,
                    rider_cost_before = ?, rider_cost_after = ?, rider_profit = ?, note = ?
                WHERE request_id = ?
            """, (
                drv["driver_id"], match["shared_km"], match["detour_km"],
                match["detour_pct"], match["saved_km"], match["money_saved"],
                match["co2_saved"], match["rider_cost_before"],
                match["rider_cost_after"], match["rider_profit"],
                f"Auto-reassigned to {drv['name']} ({drv['plate']}).",
                request_id,
            ))
            log_audit(conn, "AUTO_REASSIGN", request_id,
                      f"Reassigned {row['rider_name']} from {old_driver_id} to {drv['name']}.")
            return f"Rejected by {old_driver_id}; auto-reassigned to {drv['name']}!"
        else:
            conn.execute(
                "UPDATE ride_requests SET driver_id = NULL, note = ? WHERE request_id = ?",
                (reason, request_id),
            )
            return f"Request rejected. {reason}"


def cancel_request(conn, request_id: str) -> str:
    """Cancel a ride request and return seat to driver if previously Accepted."""
    row = conn.execute("SELECT * FROM ride_requests WHERE request_id = ?", (request_id,)).fetchone()
    if row is None:
        raise ValidationError(f"Request {request_id} not found.")
    if row["status"] == "Cancelled":
        return "Request is already cancelled."

    with db_transaction(conn):
        if row["status"] == "Accepted" and row["driver_id"]:
            conn.execute(
                "UPDATE drivers SET seats_left = MIN(total_seats, seats_left + ?) WHERE driver_id = ?",
                (row["seats_needed"], row["driver_id"]),
            )
        conn.execute(
            "UPDATE ride_requests SET status = 'Cancelled', note = 'Cancelled by user.' WHERE request_id = ?",
            (request_id,),
        )
    return f"Cancelled ride for {row['rider_name']}."


def remove_driver(conn, driver_id: str) -> str:
    """Delete a single driver record and unassign any linked requests."""
    name = delete_driver(conn, driver_id)
    if not name:
        raise ValidationError(f"Driver {driver_id} not found.")
    return f"Deleted driver {name} ({driver_id})."


def remove_request(conn, request_id: str) -> str:
    """Delete a single ride request record (restoring seat if Accepted)."""
    name = delete_request(conn, request_id)
    if not name:
        raise ValidationError(f"Request {request_id} not found.")
    return f"Deleted request {request_id} ({name})."


def update_rules_and_recheck(conn, max_detour_pct: int, max_time_diff: int) -> int:
    """Save matching rules and re-check No Match / Rejected requests via MatchQueue (FIFO)."""
    matched_count = 0
    with db_transaction(conn):
        conn.execute(
            "UPDATE settings SET max_detour_pct = ?, max_time_diff = ?, updated_at = datetime('now') WHERE id = 1",
            (int(max_detour_pct), int(max_time_diff)),
        )
        unmatched = conn.execute(
            "SELECT * FROM ride_requests WHERE status IN ('No Match', 'Rejected') ORDER BY request_id ASC"
        ).fetchall()

        q = MatchQueue()
        for r in unmatched:
            q.enqueue(dict(r))

        drivers = fetch_all_drivers(conn)
        rejected_pairs = fetch_rejected_pairs(conn)
        bst = DriverBST()
        for d in drivers:
            bst.insert(parse_time_to_minutes(d["departure_time"]), d)

        while not q.is_empty():
            r_dict = q.dequeue()
            match, reason, _cnt = _find_best_driver_match(
                r_dict, bst, rejected_pairs, max_detour_pct, max_time_diff,
            )
            if match:
                drv = match["driver"]
                conn.execute("""
                    UPDATE ride_requests
                    SET status = 'Waiting', driver_id = ?, shared_km = ?, detour_km = ?,
                        detour_pct = ?, saved_km = ?, money_saved = ?, co2_saved = ?,
                        rider_cost_before = ?, rider_cost_after = ?, rider_profit = ?, note = ?
                    WHERE request_id = ?
                """, (
                    drv["driver_id"], match["shared_km"], match["detour_km"],
                    match["detour_pct"], match["saved_km"], match["money_saved"],
                    match["co2_saved"], match["rider_cost_before"],
                    match["rider_cost_after"], match["rider_profit"],
                    f"Matched after rule update with {drv['name']}.",
                    r_dict["request_id"],
                ))
                matched_count += 1
            else:
                conn.execute(
                    "UPDATE ride_requests SET note = ? WHERE request_id = ?",
                    (reason, r_dict["request_id"]),
                )

        log_audit(conn, "UPDATE_RULES", "SETTINGS",
                  f"Rules: max {max_detour_pct}% detour, ±{max_time_diff} min. Newly matched: {matched_count}.")
    return matched_count


def lookup_driver(conn, query: str) -> dict:
    """
    Search driver by car number plate (O(1) PlateHashTable lookup)
    or fall back to SQL LIKE search on driver name / plate.
    """
    q = query.strip()
    ht = build_runtime_indexes(conn)["hash_table"]
    if not q:
        return {"found": False, "method": "None", "results": []}

    plate_hit, slot = ht.lookup(q)
    if plate_hit is not None:
        matched_drivers = [plate_hit]
        method = f"Hash Table lookup (Bucket #{slot})"
    else:
        method = "SQL LIKE search (name or plate)"
        rows = conn.execute(
            "SELECT * FROM drivers WHERE LOWER(name) LIKE ? OR LOWER(plate) LIKE ? ORDER BY driver_id",
            (f"%{q.lower()}%", f"%{q.lower()}%"),
        ).fetchall()
        matched_drivers = [dict(r) for r in rows]

    results = []
    for d in matched_drivers:
        rides = [dict(r) for r in conn.execute(
            "SELECT * FROM ride_requests WHERE driver_id = ? ORDER BY request_id",
            (d["driver_id"],),
        ).fetchall()]
        confirmed = [r for r in rides if r["status"] == "Accepted"]
        total_earned = sum(float(r["rider_cost_after"]) for r in confirmed)
        total_co2 = round(sum(float(r["co2_saved"]) for r in confirmed), 2)
        total_pax = sum(int(r["seats_needed"]) for r in confirmed)
        results.append({
            "driver": d,
            "rides_done": len(confirmed),
            "passengers": total_pax,
            "total_earned": round(total_earned),
            "co2_saved": total_co2,
            "rides": rides,
        })

    return {
        "found": len(results) > 0,
        "method": method,
        "results": results,
    }


def compute_dashboard_state(conn) -> dict:
    """Assemble KPI metrics, enriched drivers, and enriched requests for the UI."""
    settings = get_settings(conn)
    drivers = fetch_all_drivers(conn)
    requests = fetch_all_requests(conn)
    driver_map = {d["driver_id"]: d for d in drivers}

    driver_sll_map = {d["driver_id"]: RideLinkedList() for d in drivers}
    for r in requests:
        if r["driver_id"] in driver_sll_map and r["status"] in ("Accepted", "Waiting"):
            driver_sll_map[r["driver_id"]].insert_end(r)

    # Enrich drivers: compare total fare collected from riders against driver's own solo trip cost
    enriched_drivers = []
    for d in drivers:
        riders = driver_sll_map[d["driver_id"]].traverse()
        accepted_riders = [r for r in riders if r["status"] == "Accepted"]
        driver_solo_cost = round(float(d["solo_km"]) * RATE_PER_KM)
        confirmed_earned = round(sum(float(r["rider_cost_after"]) for r in accepted_riders))
        potential_earned = round(sum(float(r["rider_cost_after"]) for r in riders))
        confirmed_net = confirmed_earned - driver_solo_cost
        potential_net = potential_earned - driver_solo_cost

        enriched_drivers.append({
            **d,
            "assigned_riders": riders,
            "accepted_count": len(accepted_riders),
            "driver_solo_cost": driver_solo_cost,
            "confirmed_earned": confirmed_earned,
            "potential_earned": potential_earned,
            "confirmed_net": confirmed_net,
            "potential_net": potential_net,
        })

    # Enrich requests with driver info and a single plain-English match summary line
    enriched_requests = []
    for r in requests:
        d = driver_map.get(r["driver_id"])
        match_summary = ""
        if d:
            tdiff = time_diff_minutes(d["departure_time"], r["departure_time"])
            match_summary = (
                f"Matched with {d['name']} ({d['plate']}) • "
                f"Solo ₹{round(r['rider_cost_before'])} → Sharing ₹{round(r['rider_cost_after'])} "
                f"(Saves ₹{round(r['rider_profit'])}) • +{r['detour_pct']:.0f}% detour • {tdiff} min diff"
            )
        enriched_requests.append({
            **r,
            "driver_name": d["name"] if d else None,
            "car_name": d["car_name"] if d else None,
            "plate": d["plate"] if d else None,
            "match_summary": match_summary,
        })

    confirmed_stats = summarize_metrics(enriched_requests, statuses={"Accepted"})
    accepted_reqs = [r for r in enriched_requests if r["status"] == "Accepted"]
    waiting_reqs = [r for r in enriched_requests if r["status"] == "Waiting"]
    unmatched_reqs = [r for r in enriched_requests if r["status"] in ("No Match", "Rejected")]
    cancelled_reqs = [r for r in enriched_requests if r["status"] == "Cancelled"]

    used_driver_ids = {r["driver_id"] for r in accepted_reqs if r["driver_id"]}
    alone_driver_km = sum(float(driver_map[did]["solo_km"]) for did in used_driver_ids if did in driver_map)
    if_everyone_alone_km = round(alone_driver_km + confirmed_stats["rider_solo_km"], 1)
    actual_shared_km = round(max(0.0, if_everyone_alone_km - confirmed_stats["saved_km"]), 1)
    pct_less = round((confirmed_stats["saved_km"] / if_everyone_alone_km * 100.0), 1) if if_everyone_alone_km > 0 else 0.0

    kpis = {
        "alone_km": if_everyone_alone_km,
        "shared_km": actual_shared_km,
        "saved_km": round(confirmed_stats["saved_km"], 1),
        "money_saved": round(confirmed_stats["money_saved"]),
        "co2_saved": round(confirmed_stats["co2_saved"], 2),
        "pct_less": pct_less,
        "rider_saves": round(confirmed_stats["rider_profit"]),
        "driver_earns": round(confirmed_stats["driver_earning"]),
        "accepted_count": len(accepted_reqs),
        "waiting_count": len(waiting_reqs),
        "unmatched_count": len(unmatched_reqs),
        "cancelled_count": len(cancelled_reqs),
        "driver_count": len(drivers),
    }

    return {
        "settings": settings,
        "drivers": enriched_drivers,
        "requests": enriched_requests,
        "kpis": kpis,
    }
