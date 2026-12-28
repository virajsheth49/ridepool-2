"""
app.py — RidePool: Simple Carpool & Ride Sharing (Streamlit Edition)

Clean 3-tab layout designed for easy use and a 5-minute Semester 3 viva:
1. Ride Requests — filter, accept, reject (auto-reassign), cancel, or delete single requests
2. Drivers & Lookup — search drivers by name/plate + manage driver cards & profit breakdown
3. Summary & Database — 2 Matplotlib bar charts + SQLite view (v_confirmed_rides) + Activity Log
"""

from datetime import time as dt_time
import matplotlib.pyplot as plt
import streamlit as st

from database import (
    fetch_audit_log,
    fetch_confirmed_rides_view,
    get_connection,
    init_db,
)
from matcher import (
    accept_all_waiting,
    accept_request,
    add_driver,
    add_request,
    cancel_request,
    clear_all_data,
    compute_dashboard_state,
    lookup_driver,
    reject_request,
    remove_driver,
    remove_request,
    seed_demo_data,
    update_rules_and_recheck,
)
from models import RATE_PER_KM, RidePoolError
from places import SORTED_PLACE_NAMES, get_place_coords, haversine_km
from visuals import (
    build_distance_bar_chart,
    build_fare_bar_chart,
    build_route_map_figure,
)

# ---------------------------------------------------------------------------
# Page Setup & Styling
# ---------------------------------------------------------------------------
st.set_page_config(
    page_title="RidePool — Simple Carpool & Ride Sharing",
    page_icon="🚗",
    layout="wide",
    initial_sidebar_state="collapsed",
)

st.markdown("""
<style>
    .stApp { background-color: #f4f7fb; }
    .block-container { padding-top: 1.2rem; padding-bottom: 2.5rem; max-width: 1320px; }
    .rp-header {
        background: linear-gradient(135deg, #0f172a 0%, #1d4ed8 100%);
        color: #ffffff;
        padding: 18px 24px;
        border-radius: 16px;
        margin-bottom: 14px;
        box-shadow: 0 8px 24px rgba(15, 23, 42, 0.14);
    }
    .rp-header h1 { margin: 0; font-size: 1.85rem; color: #ffffff; font-weight: 800; }
    .rp-header p { margin: 4px 0 0 0; font-size: 0.92rem; color: #dbeafe; }
    .rp-kpi {
        background: #ffffff;
        border: 1px solid #e2e8f0;
        border-radius: 14px;
        padding: 14px 18px;
        box-shadow: 0 2px 8px rgba(15, 23, 42, 0.04);
        min-height: 118px;
    }
    .rp-kpi-green {
        background: #ecfdf5;
        border: 1px solid #a7f3d0;
    }
    .rp-kpi-label { font-size: 0.80rem; font-weight: 600; color: #64748b; margin-bottom: 4px; }
    .rp-kpi-val { font-size: 1.65rem; font-weight: 800; color: #0f172a; line-height: 1.15; }
    .rp-kpi-val-green { color: #059669; }
    .rp-kpi-sub { font-size: 0.78rem; color: #64748b; margin-top: 6px; }
    .rp-badge {
        display: inline-block;
        padding: 2px 9px;
        border-radius: 999px;
        font-size: 0.74rem;
        font-weight: 700;
        margin-right: 4px;
    }
    .rp-b-green { background: #d1fae5; color: #065f46; }
    .rp-b-amber { background: #fef3c7; color: #92400e; }
    .rp-b-red { background: #ffe4e6; color: #9f1239; }
    .rp-b-blue { background: #dbeafe; color: #1e40af; }
    .rp-b-slate { background: #e2e8f0; color: #334155; }
    .rp-seat-dot { font-size: 0.95rem; letter-spacing: 2px; }
</style>
""", unsafe_allow_html=True)


# ---------------------------------------------------------------------------
# Initialize Database & Session State
# ---------------------------------------------------------------------------
init_db()

if "highlight_id" not in st.session_state:
    st.session_state.highlight_id = "None"
if "last_flash" not in st.session_state:
    st.session_state.last_flash = None
if "rider_form_ver" not in st.session_state:
    st.session_state.rider_form_ver = 0
if "driver_form_ver" not in st.session_state:
    st.session_state.driver_form_ver = 0

LOCATION_PLACEHOLDER = "Select location"
LOCATION_OPTIONS = (LOCATION_PLACEHOLDER,) + SORTED_PLACE_NAMES

conn = get_connection()

# Auto-seed demo data once if database is empty on first run
if "bootstrapped" not in st.session_state:
    existing_d = conn.execute("SELECT COUNT(*) FROM drivers").fetchone()[0]
    existing_r = conn.execute("SELECT COUNT(*) FROM ride_requests").fetchone()[0]
    if existing_d == 0 and existing_r == 0:
        seed_demo_data(conn)
    st.session_state.bootstrapped = True


def notify(message: str, level: str = "success") -> None:
    st.session_state.last_flash = (level, message)


def render_badge(text: str, style: str = "blue") -> str:
    return f'<span class="rp-badge rp-b-{style}">{text}</span>'


def status_badge(status: str, driver_name: str = None) -> str:
    if status == "Accepted":
        return render_badge("✓ Accepted", "green")
    if status == "Waiting":
        label = f"⏳ Waiting for {driver_name}" if driver_name else "⏳ Waiting"
        return render_badge(label, "amber")
    if status == "No Match":
        return render_badge("! No Match", "red")
    if status == "Rejected":
        return render_badge("✕ Rejected", "red")
    return render_badge("⊘ Cancelled", "slate")


def fmt_signed_inr(value: int) -> str:
    return f"+₹{value}" if value >= 0 else f"-₹{abs(value)}"


# ---------------------------------------------------------------------------
# Header Banner & Top Bar (Status Message + Reset Demo Only)
# ---------------------------------------------------------------------------
st.markdown("""
<div class="rp-header">
    <h1>🚗 RidePool</h1>
    <p>Simple Carpool &amp; Ride Sharing • Built with Python, Data Structures, SQLite DBMS, Matplotlib &amp; Streamlit</p>
</div>
""", unsafe_allow_html=True)
st.caption("💡 Tip: Try searching plate **GJ-01-AB-1234** in the **Drivers & Lookup** tab to see instant driver lookup & ride history.")

state = compute_dashboard_state(conn)
kpis = state["kpis"]
settings = state["settings"]
drivers = state["drivers"]
requests = state["requests"]

top_left, top_right = st.columns([5.2, 1.2])
with top_left:
    if st.session_state.last_flash:
        lvl, msg = st.session_state.last_flash
        if lvl == "error":
            st.error(msg)
        elif lvl == "warning":
            st.warning(msg)
        elif lvl == "info":
            st.info(msg)
        else:
            st.success(msg)
    else:
        st.caption(
            f"📍 Ahmedabad • Rules: Max **{settings['max_detour_pct']}%** detour • "
            f"**±{settings['max_time_diff']} mins** window"
        )
with top_right:
    if st.button("↻ Reset Demo", type="primary", width="stretch"):
        seed_demo_data(conn)
        st.session_state.highlight_id = "None"
        notify("Demo dataset restored (3 drivers, 4 requests).", "success")
        st.rerun()

# ---------------------------------------------------------------------------
# 4-Column KPI Summary Strip
# ---------------------------------------------------------------------------
k1, k2, k3, k4 = st.columns(4)
with k1:
    st.markdown(f"""
    <div class="rp-kpi">
        <div class="rp-kpi-label">If Everyone Drove Alone</div>
        <div class="rp-kpi-val">{kpis['alone_km']:.1f} km</div>
        <div class="rp-kpi-sub">Total km if confirmed riders went separately</div>
    </div>
    """, unsafe_allow_html=True)
with k2:
    st.markdown(f"""
    <div class="rp-kpi">
        <div class="rp-kpi-label">By Sharing Rides</div>
        <div class="rp-kpi-val">{kpis['shared_km']:.1f} km</div>
        <div class="rp-kpi-sub">Actual km driven in shared cars</div>
    </div>
    """, unsafe_allow_html=True)
with k3:
    st.markdown(f"""
    <div class="rp-kpi rp-kpi-green">
        <div class="rp-kpi-label" style="color:#065f46;">Total Saved (Fuel &amp; CO₂)</div>
        <div class="rp-kpi-val rp-kpi-val-green">{kpis['saved_km']:.1f} km {render_badge(f"₹{kpis['money_saved']} saved", "green")}</div>
        <div class="rp-kpi-sub" style="color:#047857;">
            {kpis['co2_saved']:.2f} kg CO₂ reduced • {kpis['pct_less']:.1f}% less driving<br/>
            Rider Saves ₹{kpis['rider_saves']} • Driver Earns ₹{kpis['driver_earns']}
        </div>
    </div>
    """, unsafe_allow_html=True)
with k4:
    st.markdown(f"""
    <div class="rp-kpi">
        <div class="rp-kpi-label">Ride Request Status</div>
        <div class="rp-kpi-val">{kpis['accepted_count']} accepted</div>
        <div class="rp-kpi-sub">
            {render_badge(f"{kpis['waiting_count']} waiting", "amber")}
            {kpis['driver_count']} driver(s) • {kpis['unmatched_count']} declined / no match
        </div>
    </div>
    """, unsafe_allow_html=True)

st.write("")

# ---------------------------------------------------------------------------
# Main Workspace: Left = Forms & Rules | Right = Live Route Map
# ---------------------------------------------------------------------------
left_col, right_col = st.columns([1.0, 1.35], gap="large")

with left_col:
    st.subheader("Book or Offer a Ride")
    tab_rider, tab_driver = st.tabs(["🙋 I Need a Ride", "🚘 I Have a Car"])

    with tab_rider:
        rv = st.session_state.rider_form_ver
        r_name = st.text_input("Your Name", placeholder="e.g., Rahul", key=f"rider_name_{rv}")
        fc1, fc2 = st.columns(2)
        with fc1:
            r_from = st.selectbox("From (Start Location)", LOCATION_OPTIONS,
                                  index=0, key=f"rider_from_{rv}")
        with fc2:
            r_to = st.selectbox("To (Destination)", LOCATION_OPTIONS,
                                index=0, key=f"rider_to_{rv}")
        tc1, tc2 = st.columns(2)
        with tc1:
            r_time = st.time_input("Departure Time", value=dt_time(8, 45), key=f"rider_time_{rv}")
        with tc2:
            r_seats = st.number_input("Seats Needed", min_value=1, max_value=6, value=1, step=1,
                                      key=f"rider_seats_{rv}")

        # Live Estimated Fare Preview only when both locations are chosen and different
        if r_from != LOCATION_PLACEHOLDER and r_to != LOCATION_PLACEHOLDER and r_from != r_to:
            est_km = haversine_km(*get_place_coords(r_from), *get_place_coords(r_to))
            est_fare = round(est_km * RATE_PER_KM * int(r_seats))
            est_shared = round(est_fare * 0.70)
            st.caption(
                f"Estimated solo distance: **{est_km:.1f} km**  •  "
                f"Approx. solo fare: **₹{est_fare}** ({est_km:.1f} km × ₹{int(RATE_PER_KM)}/km × {int(r_seats)} seat{'s' if r_seats > 1 else ''})  •  "
                f"Est. sharing: **~₹{est_shared}**"
            )
        elif r_from != LOCATION_PLACEHOLDER and r_to != LOCATION_PLACEHOLDER and r_from == r_to:
            st.caption("Start location and destination must be different.")

        if st.button("Find Driver & Send Request", type="primary", width="stretch", key="submit_rider"):
            if not r_name.strip():
                st.warning("⚠️ Please enter your name before finding a driver.")
            elif r_from == LOCATION_PLACEHOLDER or r_to == LOCATION_PLACEHOLDER:
                st.warning("⚠️ Please select both a start location and a destination.")
            elif r_from == r_to:
                st.warning("⚠️ Start location and destination must be different.")
            else:
                try:
                    res = add_request(conn, r_name.strip(), r_from, r_to,
                                      r_time.strftime("%H:%M"), int(r_seats))
                    if res["status"] == "Waiting":
                        notify(f"Request {res['request_id']} matched with {res['driver']} (waiting for reply)!", "success")
                    else:
                        notify(f"Request {res['request_id']} saved as No Match: {res['reason']}", "warning")
                    # Bump widget key version so all fields reset cleanly on rerun
                    st.session_state.rider_form_ver += 1
                    st.rerun()
                except RidePoolError as exc:
                    st.error(str(exc))

    with tab_driver:
        dv = st.session_state.driver_form_ver
        with st.form(f"form_driver_{dv}", clear_on_submit=False):
            d_name = st.text_input("Driver Name", placeholder="e.g., Karan Mehta", key=f"drv_name_{dv}")
            cc1, cc2 = st.columns(2)
            with cc1:
                d_car = st.text_input("Car Name", placeholder="e.g., Swift Dzire, Hyundai i20", key=f"drv_car_{dv}")
            with cc2:
                d_plate = st.text_input("Number Plate", placeholder="e.g., GJ-01-XY-4321", key=f"drv_plate_{dv}")
            dc1, dc2 = st.columns(2)
            with dc1:
                d_from = st.selectbox("From (Start Location)", LOCATION_OPTIONS,
                                      index=0, key=f"drv_from_{dv}")
            with dc2:
                d_to = st.selectbox("To (Destination)", LOCATION_OPTIONS,
                                    index=0, key=f"drv_to_{dv}")
            dt1, dt2 = st.columns(2)
            with dt1:
                d_time = st.time_input("Departure Time", value=dt_time(8, 45), key=f"drv_time_{dv}")
            with dt2:
                d_seats = st.number_input("Empty Seats in Car", min_value=1, max_value=6, value=2, step=1,
                                          key=f"drv_seats_{dv}")
            submitted_driver = st.form_submit_button("Publish My Ride", type="primary", width="stretch")

        if submitted_driver:
            if not d_name.strip():
                st.warning("⚠️ Please enter the driver name before publishing a ride.")
            elif not d_plate.strip():
                st.warning("⚠️ Please enter the car number plate.")
            elif d_from == LOCATION_PLACEHOLDER or d_to == LOCATION_PLACEHOLDER:
                st.warning("⚠️ Please select both a start location and a destination.")
            elif d_from == d_to:
                st.warning("⚠️ Start location and destination must be different.")
            else:
                try:
                    drv = add_driver(conn, d_name.strip(), d_car, d_plate, d_from, d_to,
                                     d_time.strftime("%H:%M"), int(d_seats))
                    notify(f"Published {drv.driver_id}: {drv.name} — {drv.car_name} ({drv.plate})!", "success")
                    st.session_state.driver_form_ver += 1
                    st.rerun()
                except RidePoolError as exc:
                    st.error(str(exc))

    # Matching Rules + safeguarded Clear All inside expander
    with st.expander(f"⚙ Matching Rules (Max {settings['max_detour_pct']}% detour • ±{settings['max_time_diff']} min)"):
        new_detour = st.slider(
            "How far out of the way can a driver go? (%)",
            min_value=5, max_value=60, step=5, value=int(settings["max_detour_pct"]),
        )
        new_time = st.slider(
            "Allowed time difference (± mins)",
            min_value=5, max_value=90, step=5, value=int(settings["max_time_diff"]),
        )
        if st.button("Save & Re-check Unmatched", width="stretch"):
            matched_cnt = update_rules_and_recheck(conn, new_detour, new_time)
            notify(
                f"Rules updated ({new_detour}% detour, ±{new_time} min). Newly matched: {matched_cnt}.",
                "success" if matched_cnt > 0 else "info",
            )
            st.rerun()

        st.divider()
        st.caption("Danger Zone")
        confirm_clear = st.checkbox("Yes, delete all drivers and ride requests")
        if st.button("🗑 Clear All Data", width="stretch", disabled=not confirm_clear):
            clear_all_data(conn)
            st.session_state.highlight_id = "None"
            notify("Cleared all drivers and ride requests.", "warning")
            st.rerun()

with right_col:
    mc1, mc2, mc3 = st.columns([1.8, 1.5, 0.9])
    with mc1:
        st.subheader("Live Route Map")
    hl_options = ["None"] + [d["driver_id"] for d in drivers] + [r["request_id"] for r in requests]
    hl_labels = {"None": "Show Whole Map"}
    for d in drivers:
        hl_labels[d["driver_id"]] = f"🚘 {d['driver_id']}: {d['name']}"
    for r in requests:
        hl_labels[r["request_id"]] = f"🙋 {r['request_id']}: {r['rider_name']}"
    with mc2:
        selected_hl = st.selectbox(
            "Highlight Route",
            hl_options,
            index=hl_options.index(st.session_state.highlight_id) if st.session_state.highlight_id in hl_options else 0,
            format_func=lambda x: hl_labels.get(x, x),
            label_visibility="collapsed",
        )
        st.session_state.highlight_id = selected_hl
    with mc3:
        show_lbls = st.checkbox("Labels", value=True)

    map_fig = build_route_map_figure(drivers, requests, highlight_id=selected_hl, show_labels=show_lbls)
    st.pyplot(map_fig, width="stretch")
    plt.close(map_fig)

    st.caption(
        "Legend:  **– – –** Driver's own route (gray)  •  **━━━** Accepted shared ride (green)  •  "
        "**━━━** Waiting for reply (orange)  •  **······** No match / Rejected (red)"
    )

st.divider()

# ---------------------------------------------------------------------------
# Exactly 3 Clean Bottom Tabs
# ---------------------------------------------------------------------------
tab_requests, tab_drivers_lookup, tab_summary_db = st.tabs([
    f"📋 Ride Requests ({len(requests)})",
    f"🚘 Drivers & Lookup ({len(drivers)})",
    "📊 Summary & Database",
])

# === TAB 1: Ride Requests ===
with tab_requests:
    rh1, rh2 = st.columns([3, 1.2])
    with rh1:
        filter_choice = st.radio(
            "Filter Ride Requests",
            ["All", "Waiting", "Accepted", "No Match / Rejected", "Cancelled"],
            horizontal=True,
            label_visibility="collapsed",
        )
    with rh2:
        if st.button("✓ Accept All Waiting", width="stretch", disabled=kpis["waiting_count"] == 0):
            acc, skip = accept_all_waiting(conn)
            notify(f"Accepted {acc} waiting ride(s)" + (f", skipped {skip}." if skip else "."), "success")
            st.rerun()

    if filter_choice == "All":
        filtered_reqs = requests
    elif filter_choice == "No Match / Rejected":
        filtered_reqs = [r for r in requests if r["status"] in ("No Match", "Rejected")]
    else:
        filtered_reqs = [r for r in requests if r["status"] == filter_choice]

    if not filtered_reqs:
        st.info("No requests match this filter.")
    else:
        for r in filtered_reqs:
            with st.container(border=True):
                rc1, rc2 = st.columns([3.4, 1.4])
                with rc1:
                    badge_html = status_badge(r["status"], r["driver_name"])
                    st.markdown(
                        f"**{r['request_id']} • {r['rider_name']}** ({r['seats_needed']} seat{'s' if r['seats_needed'] > 1 else ''}) &nbsp; {badge_html}",
                        unsafe_allow_html=True,
                    )
                    st.caption(
                        f"📍 **{r['start_place']} → {r['end_place']}**  •  "
                        f"🕒 {r['departure_time']} ({r['solo_km']:.1f} km solo)"
                    )
                    if r["match_summary"]:
                        st.markdown(f"**{r['match_summary']}**")
                    else:
                        st.write(r["note"])
                with rc2:
                    if st.button("🗺 View on Map", key=f"map_{r['request_id']}", width="stretch"):
                        st.session_state.highlight_id = r["request_id"]
                        st.rerun()
                    if r["status"] == "Waiting" and r["driver_name"]:
                        if st.button("✓ Accept", key=f"acc_{r['request_id']}",
                                     type="primary", width="stretch"):
                            try:
                                notify(accept_request(conn, r["request_id"]), "success")
                            except RidePoolError as exc:
                                notify(str(exc), "error")
                            st.rerun()
                        if st.button("✕ Reject", key=f"rej_{r['request_id']}", width="stretch"):
                            try:
                                notify(reject_request(conn, r["request_id"]), "warning")
                            except RidePoolError as exc:
                                notify(str(exc), "error")
                            st.rerun()
                    if r["status"] in ("Accepted", "Waiting"):
                        if st.button("⊘ Cancel Ride", key=f"can_{r['request_id']}", width="stretch"):
                            notify(cancel_request(conn, r["request_id"]), "info")
                            st.rerun()
                    if st.button("🗑 Delete", key=f"del_r_{r['request_id']}", width="stretch"):
                        try:
                            notify(remove_request(conn, r["request_id"]), "warning")
                            if st.session_state.highlight_id == r["request_id"]:
                                st.session_state.highlight_id = "None"
                        except RidePoolError as exc:
                            notify(str(exc), "error")
                        st.rerun()

# === TAB 2: Drivers & Lookup ===
with tab_drivers_lookup:
    st.markdown("### Search Driver (Name or Number Plate)")
    lq1, lq2 = st.columns([3.8, 1])
    with lq1:
        lookup_q = st.text_input(
            "Driver name or car number plate",
            placeholder="e.g., Rajesh or GJ-01-AB-1234",
            label_visibility="collapsed",
        )
    with lq2:
        st.button("🔎 Search", type="primary", width="stretch")

    if lookup_q.strip():
        res = lookup_driver(conn, lookup_q)
        st.caption(f"Lookup method: **{res['method']}**")
        if not res["found"]:
            st.warning(f"No driver found matching `{lookup_q}`.")
        else:
            for item in res["results"]:
                d = item["driver"]
                with st.container(border=True):
                    st.markdown(
                        f"**🚘 {d['name']} ({d['driver_id']})** — {d['start_place']} → {d['end_place']} @ {d['departure_time']} &nbsp; "
                        + render_badge(f"{d['seats_left']}/{d['total_seats']} seats free", "blue"),
                        unsafe_allow_html=True,
                    )
                    sc1, sc2, sc3, sc4 = st.columns(4)
                    sc1.metric("Car & Plate", d["plate"], d["car_name"])
                    sc2.metric("Rides Done", item["rides_done"])
                    sc3.metric("Passengers", item["passengers"])
                    sc4.metric("Total Earned", f"₹{item['total_earned']}", f"{item['co2_saved']:.2f} kg CO₂ saved")

                    if item["rides"]:
                        table_rows = [{
                            "Customer": rr["rider_name"],
                            "Route": f"{rr['start_place']} → {rr['end_place']}",
                            "Time": rr["departure_time"],
                            "Seats": rr["seats_needed"],
                            "Status": rr["status"],
                            "Alone → Sharing": f"₹{round(rr['rider_cost_before'])} → ₹{round(rr['rider_cost_after'])}",
                            "Saved km": f"{rr['saved_km']:.1f}",
                        } for rr in item["rides"]]
                        st.dataframe(table_rows, width="stretch", hide_index=True)
                    else:
                        st.caption("No ride requests assigned to this driver yet.")

    st.divider()
    st.markdown(f"### All Drivers Offering Rides ({len(drivers)})")
    if not drivers:
        st.info("No drivers available. Offer a ride above or click **Reset Demo**.")
    else:
        for d in drivers:
            taken = d["total_seats"] - d["seats_left"]
            dots = "● " * taken + "○ " * d["seats_left"]
            with st.container(border=True):
                dc1, dc2 = st.columns([3.4, 1.4])
                with dc1:
                    st.markdown(
                        f"**{d['driver_id']} • {d['name']}** &nbsp; "
                        + render_badge(f"{d['seats_left']} of {d['total_seats']} seats free", "blue")
                        + f' &nbsp; <span class="rp-seat-dot">{dots.strip()}</span>',
                        unsafe_allow_html=True,
                    )
                    st.caption(
                        f"🚗 {d['car_name']} (`{d['plate']}`)  •  **{d['start_place']} → {d['end_place']}**  •  "
                        f"Leaves {d['departure_time']} • {d['solo_km']:.1f} km trip"
                    )
                with dc2:
                    if st.button("🗺 Highlight on Map", key=f"dmap_{d['driver_id']}", width="stretch"):
                        st.session_state.highlight_id = d["driver_id"]
                        st.rerun()
                    if st.button("🗑 Delete", key=f"del_d_{d['driver_id']}", width="stretch"):
                        try:
                            notify(remove_driver(conn, d["driver_id"]), "warning")
                            if st.session_state.highlight_id == d["driver_id"]:
                                st.session_state.highlight_id = "None"
                        except RidePoolError as exc:
                            notify(str(exc), "error")
                        st.rerun()

                assigned = d["assigned_riders"]
                if not assigned:
                    st.caption(
                        f"No riders assigned yet. Driver solo trip cost ≈ **₹{d['driver_solo_cost']}**."
                    )
                else:
                    st.markdown(f"Assigned riders (**{len(assigned)}**):")
                    for i, ar in enumerate(assigned, start=1):
                        st.markdown(
                            f"&nbsp;&nbsp;• {i}. **{ar['rider_name']}** {status_badge(ar['status'])} — "
                            f"{ar['start_place']} → {ar['end_place']} | "
                            f"Alone ₹{round(ar['rider_cost_before'])} → Sharing ₹{round(ar['rider_cost_after'])}",
                            unsafe_allow_html=True,
                        )
                    profit_msg = (
                        f"Confirmed collected: **₹{d['confirmed_earned']}** vs. solo trip cost **₹{d['driver_solo_cost']}** "
                        f"(Net: **{fmt_signed_inr(d['confirmed_net'])}**)"
                    )
                    if len(assigned) > d["accepted_count"]:
                        profit_msg += (
                            f"  •  If all waiting accepted: **₹{d['potential_earned']}** collected "
                            f"(Net: **{fmt_signed_inr(d['potential_net'])}**)"
                        )
                    if d["confirmed_net"] >= 0:
                        st.success(profit_msg)
                    else:
                        st.info(profit_msg)

# === TAB 3: Summary & Database ===
with tab_summary_db:
    ch1, ch2 = st.columns(2, gap="large")
    with ch1:
        fig_dist = build_distance_bar_chart(kpis)
        st.pyplot(fig_dist, width="stretch")
        plt.close(fig_dist)
    with ch2:
        fig_fare = build_fare_bar_chart(requests)
        st.pyplot(fig_fare, width="stretch")
        plt.close(fig_fare)

    st.divider()
    st.markdown("### Confirmed Shared Rides (`v_confirmed_rides` SQLite View)")
    confirmed_view = fetch_confirmed_rides_view(conn)
    if confirmed_view:
        st.dataframe(
            [{
                "Request": row["request_id"],
                "Driver": f"{row['driver_name']} ({row['plate']})",
                "Rider": row["rider_name"],
                "Rider Route": row["rider_route"],
                "Time": row["departure_time"],
                "Detour %": f"{row['detour_pct']:.1f}%",
                "Saved km": f"{row['saved_km']:.1f}",
                "Fare (₹)": f"₹{round(row['rider_cost_before'])} → ₹{round(row['rider_cost_after'])}",
                "CO₂ Saved": f"{row['co2_saved']:.2f} kg",
            } for row in confirmed_view],
            width="stretch",
            hide_index=True,
        )
    else:
        st.info("No confirmed rides in `v_confirmed_rides` yet.")

    st.markdown("### Activity Log (SQLite Audit Trail)")
    audit_rows = fetch_audit_log(conn, limit=30)
    if audit_rows:
        st.dataframe(
            [{
                "Time (UTC)": a["timestamp"],
                "Action": a["action"],
                "ID": a["ref_id"],
                "Details": a["details"],
            } for a in audit_rows],
            width="stretch",
            hide_index=True,
        )
    else:
        st.caption("Activity log is empty.")

conn.close()
