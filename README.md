# RidePool — Simple Carpool & Ride Sharing (Streamlit)

A clean, viva-ready carpool & ride-sharing app built with **Python, Data Structures, SQLite DBMS, Matplotlib, NumPy, and Streamlit**.

## Features (3 Clean Tabs)
1. **Ride Requests** — filter by status, accept (single or bulk), reject with auto-reassign, cancel, or delete a single request. Each matched card shows one clear plain-English summary line.
2. **Drivers & Lookup** — search drivers by name (`SQL LIKE`) or car number plate (`PlateHashTable` O(1) lookup), view ride history & solo-vs-shared driver net profit, highlight routes on the map, or delete a single driver.
3. **Summary & Database** — two Matplotlib bar charts (*Distance Comparison* and *Rider Fare: Alone vs. Sharing*), the `v_confirmed_rides` SQLite view, and the compact Activity Log table.

## Project Files
- `app.py` — Streamlit UI (header, 4 KPI cards, forms + matching rules, live route map, 3 tabs)
- `matcher.py` — Ride matching, fare/profit calculation, auto-reassignment, and single-record deletes
- `data_structures.py` — `DriverBST`, `MatchPriorityQueue`, `MatchQueue`, `RideLinkedList`, `PlateHashTable`
- `database.py` — Normalized SQLite schema (`settings`, `drivers`, `ride_requests`, `rejected_pairs`, `audit_log`), triggers, `v_confirmed_rides` view, and transactions
- `models.py` — OOP classes (`Participant`, `Driver`, `RideRequest`), custom exceptions, and fare/CO₂ summary helpers
- `places.py` — Ahmedabad areas catalog, Haversine distance, shared-route estimator, and time helpers
- `visuals.py` — Matplotlib Ahmedabad route map and 2 bar charts
- `requirements.txt` — `streamlit`, `matplotlib`, `numpy`

## Run Locally
```powershell
pip install -r requirements.txt
streamlit run app.py
```
Open `http://localhost:8501` in your browser.
