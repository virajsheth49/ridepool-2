# RidePool — Simple Carpool & Ride Sharing (Streamlit)

A clean, viva-ready carpool & ride-sharing app for **Ahmedabad** built with **Python, Data Structures, SQLite DBMS, Matplotlib, NumPy, and Streamlit**.

## Features (3 Clean Tabs)
- **Top Bar & KPIs:** RidePool header, quick demo tip, `Reset Demo` button, and 4 live KPI cards (*If Everyone Drove Alone*, *By Sharing Rides*, *Total Saved Fuel & CO₂*, *Ride Request Status*).
- **Booking & Offer Forms:** `I Need a Ride` (with live estimated distance & solo fare preview before submitting) and `I Have a Car`, plus a `Matching Rules` expander containing the detour/time sliders and a safeguarded `Clear All Data` control.
- **Live Route Map:** Schematic Matplotlib Ahmedabad map with route highlighting and toggleable locality labels.
- **3 Bottom Tabs:**
  1. **Ride Requests** — filter by status, accept (single or bulk), reject with auto-reassign, cancel, or delete a single request. Each matched card shows one clear plain-English summary line.
  2. **Drivers & Lookup** — search drivers by name (`SQL LIKE`) or car number plate (`PlateHashTable` O(1) lookup), view ride history and solo-vs-collected driver net profit, highlight routes on the map, or delete a single driver.
  3. **Summary & Database** — two Matplotlib bar charts (*Distance Comparison: Alone vs. Shared vs. Saved km* and *Rider Fare: Alone vs. Sharing*), the `v_confirmed_rides` SQLite view, and the compact Activity Log table.

## Project Structure
- `app.py` — Streamlit UI (header, KPIs, forms with fare preview, live map, 3 tabs)
- `matcher.py` — Matching engine, fare/CO₂/profit calculations, auto-reassignment, lookup, and single-record deletes
- `data_structures.py` — `DriverBST`, `MatchPriorityQueue`, `MatchQueue`, `RideLinkedList`, and `PlateHashTable`
- `database.py` — Normalized SQLite schema (`settings`, `drivers`, `ride_requests`, `rejected_pairs`, `audit_log`), triggers, `v_confirmed_rides` view, and explicit transactions
- `models.py` — OOP models (`Participant`, `Driver`, `RideRequest`), custom exceptions, and fare/metric helpers
- `places.py` — Ahmedabad areas catalog, Haversine distance, shared-route estimator, and time helpers
- `visuals.py` — Matplotlib Ahmedabad route map and 2 summary bar charts
- `requirements.txt` — `streamlit`, `matplotlib`, `numpy`

## Run Locally
```powershell
pip install -r requirements.txt
streamlit run app.py
```
Then open `http://localhost:8501` in your browser.

## Deploy on Streamlit Community Cloud
1. Push this repository to GitHub.
2. Open https://share.streamlit.io and sign in with GitHub.
3. Click **Create app**, choose your repository, branch (`main`), and main file path `app.py`.
4. Click **Deploy** — Streamlit Cloud installs `requirements.txt` and gives you a live public URL.
