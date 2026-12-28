"""
visuals.py — Matplotlib Ahmedabad Route Map & 2 Simple Bar Charts.
"""

import matplotlib.pyplot as plt
import numpy as np
from places import AHMEDABAD_PLACES, RING_ROAD_LOOP, SABARMATI_RIVER

COLOR_DRIVER = "#64748b"
COLOR_ACCEPTED = "#059669"
COLOR_WAITING = "#d97706"
COLOR_UNMATCHED = "#e11d48"
COLOR_PRIMARY = "#2563eb"
COLOR_SLATE = "#0f172a"


def build_route_map_figure(drivers: list, requests: list,
                           highlight_id: str = "None",
                           show_labels: bool = True):
    """
    Schematic Ahmedabad Live Route Map rendered with Matplotlib:
      - Dashed gray: Driver's own route
      - Solid green: Accepted shared ride
      - Solid orange: Waiting for reply
      - Dotted red: No match / Rejected
    """
    fig, ax = plt.subplots(figsize=(7.6, 4.9), dpi=110)
    fig.patch.set_facecolor("#ffffff")
    ax.set_facecolor("#f8fafc")

    ring = np.array(RING_ROAD_LOOP, dtype=float)
    river = np.array(SABARMATI_RIVER, dtype=float)

    ax.plot(ring[:, 1], ring[:, 0], color="#cbd5e1", linestyle="-.", linewidth=1.2, alpha=0.8, zorder=1, label="_nolegend_")
    ax.plot(river[:, 1], river[:, 0], color="#7dd3fc", linewidth=6.5, solid_capstyle="round", alpha=0.65, zorder=1, label="_nolegend_")
    ax.plot(river[:, 1], river[:, 0], color="#38bdf8", linewidth=1.0, alpha=0.8, zorder=1, label="_nolegend_")

    bg_lons = [v[1] for v in AHMEDABAD_PLACES.values()]
    bg_lats = [v[0] for v in AHMEDABAD_PLACES.values()]
    ax.scatter(bg_lons, bg_lats, s=14, color="#94a3b8", alpha=0.35, zorder=2)

    active_places = set()
    used_labels = set()

    for d in drivers:
        is_hl = (highlight_id == d["driver_id"])
        lw = 3.6 if is_hl else 2.0
        alpha = 1.0 if (highlight_id == "None" or is_hl) else 0.35
        lbl = "Driver's own route" if "driver" not in used_labels else "_nolegend_"
        used_labels.add("driver")
        ax.plot([d["start_lon"], d["end_lon"]], [d["start_lat"], d["end_lat"]],
                linestyle="--", color=COLOR_DRIVER, linewidth=lw, alpha=alpha, zorder=3, label=lbl)
        ax.scatter([d["start_lon"]], [d["start_lat"]], s=65 if is_hl else 45,
                   color=COLOR_SLATE, edgecolor="#ffffff", linewidth=1.2, zorder=5, alpha=alpha)
        ax.scatter([d["end_lon"]], [d["end_lat"]], s=75 if is_hl else 52,
                   color="#ffffff", edgecolor=COLOR_SLATE, linewidth=2.0, zorder=5, alpha=alpha)
        active_places.add((d["start_place"], d["start_lon"], d["start_lat"]))
        active_places.add((d["end_place"], d["end_lon"], d["end_lat"]))

    for r in requests:
        if r["status"] == "Cancelled":
            continue
        is_hl = (highlight_id == r["request_id"] or (r["driver_id"] and highlight_id == r["driver_id"]))
        alpha = 1.0 if (highlight_id == "None" or is_hl) else 0.28
        lw = 3.8 if is_hl else 2.6

        if r["status"] == "Accepted":
            color, ls, key, text_lbl = COLOR_ACCEPTED, "-", "acc", "Accepted shared ride"
        elif r["status"] == "Waiting":
            color, ls, key, text_lbl = COLOR_WAITING, "-", "wait", "Waiting for reply"
        else:
            color, ls, key, text_lbl = COLOR_UNMATCHED, ":", "unm", "No match / Rejected"

        lbl = text_lbl if key not in used_labels else "_nolegend_"
        used_labels.add(key)
        xs = [r["start_lon"], r["end_lon"]]
        ys = [r["start_lat"], r["end_lat"]]
        ax.plot(xs, ys, linestyle=ls, color=color, linewidth=lw, alpha=alpha, zorder=4, label=lbl)
        ax.scatter(xs, ys, s=50 if is_hl else 36, color=color,
                   edgecolor="#ffffff", linewidth=1.1, zorder=6, alpha=alpha)
        active_places.add((r["start_place"], r["start_lon"], r["start_lat"]))
        active_places.add((r["end_place"], r["end_lon"], r["end_lat"]))

    if show_labels:
        custom_offsets = {
            "Navrangpura": (-68, 7),
            "Ashram Road": (7, -11),
            "Paldi": (-36, -12),
            "Satellite": (-54, 4),
            "Vastrapur": (7, 5),
            "Thaltej": (-44, 6),
            "Sola": (7, 4),
            "Science City": (-74, 5),
            "Prahlad Nagar": (-40, -14),
            "Bopal": (-34, 7),
            "Maninagar": (6, -12),
            "Sabarmati": (7, -4),
            "Chandkheda": (-40, 8),
        }
        seen_names = set()
        for name, lon, lat in active_places:
            if name in seen_names:
                continue
            seen_names.add(name)
            ox, oy = custom_offsets.get(name, (5, 5))
            ax.annotate(
                name, (lon, lat),
                xytext=(ox, oy), textcoords="offset points",
                fontsize=7.3, fontweight="bold", color=COLOR_SLATE,
                bbox=dict(boxstyle="round,pad=0.18", facecolor="#ffffff", edgecolor="#e2e8f0", alpha=0.90),
                zorder=7,
            )

    ax.text(72.573, 23.035, "Sabarmati River", fontsize=7, color="#0284c7",
            alpha=0.75, rotation=74, ha="center", va="center")
    ax.set_title("Ahmedabad Live Route Map", fontsize=11, fontweight="bold", color=COLOR_SLATE, pad=10)
    ax.set_xlabel("Longitude (°E)", fontsize=8.5, color="#475569")
    ax.set_ylabel("Latitude (°N)", fontsize=8.5, color="#475569")
    ax.tick_params(labelsize=7.5, colors="#64748b")
    ax.grid(True, linestyle=":", color="#cbd5e1", alpha=0.7)

    all_lons = [p[1] for p in active_places]
    all_lats = [p[2] for p in active_places]
    if all_lons and all_lats:
        pad_x = max(0.025, (max(all_lons) - min(all_lons)) * 0.22)
        pad_y = max(0.018, (max(all_lats) - min(all_lats)) * 0.22)
        ax.set_xlim(min(all_lons) - pad_x, max(all_lons) + pad_x)
        ax.set_ylim(min(all_lats) - pad_y, max(all_lats) + pad_y)
    else:
        ax.set_xlim(72.45, 72.68)
        ax.set_ylim(22.97, 23.13)

    if used_labels:
        ax.legend(loc="lower left", fontsize=7.5, frameon=True, facecolor="#ffffff", edgecolor="#e2e8f0")

    plt.tight_layout()
    return fig


def build_distance_bar_chart(kpis: dict):
    """Bar chart comparing Alone vs. Shared vs. Saved distance (km)."""
    fig, ax = plt.subplots(figsize=(5.6, 3.6), dpi=105)
    fig.patch.set_facecolor("#ffffff")

    labels = ["Alone (km)", "Shared (km)", "Saved (km)"]
    values = [kpis["alone_km"], kpis["shared_km"], kpis["saved_km"]]
    colors = [COLOR_DRIVER, COLOR_PRIMARY, COLOR_ACCEPTED]

    bars = ax.bar(labels, values, color=colors, width=0.52, edgecolor="#ffffff")
    ax.set_title("Distance Comparison: Alone vs. Shared vs. Saved (km)",
                 fontsize=10, fontweight="bold", color=COLOR_SLATE, pad=10)
    ax.set_ylabel("Kilometers (km)", fontsize=8.5)
    ax.grid(axis="y", linestyle=":", alpha=0.6)
    ax.set_ylim(0, max(values + [5.0]) * 1.2)
    for bar, val in zip(bars, values):
        ax.text(bar.get_x() + bar.get_width() / 2, val + 0.3, f"{val:.1f} km",
                ha="center", va="bottom", fontsize=8.5, fontweight="bold", color=COLOR_SLATE)

    plt.tight_layout()
    return fig


def build_fare_bar_chart(requests: list):
    """Grouped bar chart comparing Rider Fare: Alone vs. Sharing (INR)."""
    fig, ax = plt.subplots(figsize=(5.6, 3.6), dpi=105)
    fig.patch.set_facecolor("#ffffff")

    matched = [r for r in requests if r["status"] in ("Accepted", "Waiting")]
    if matched:
        names = [r["rider_name"].split()[0] for r in matched]
        alone_fares = [float(r["rider_cost_before"]) for r in matched]
        shared_fares = [float(r["rider_cost_after"]) for r in matched]
        x = np.arange(len(names))
        width = 0.36
        bars1 = ax.bar(x - width / 2, alone_fares, width, label="Alone Fare (₹)", color="#94a3b8")
        bars2 = ax.bar(x + width / 2, shared_fares, width, label="Sharing Fare (₹)", color=COLOR_ACCEPTED)
        ax.set_xticks(x)
        ax.set_xticklabels(names, fontsize=8.5)
        ax.set_ylim(0, max(alone_fares + [20.0]) * 1.25)
        for bar in bars1:
            h = bar.get_height()
            ax.text(bar.get_x() + bar.get_width() / 2, h + 1, f"₹{round(h)}",
                    ha="center", va="bottom", fontsize=7.5, color="#475569")
        for bar in bars2:
            h = bar.get_height()
            ax.text(bar.get_x() + bar.get_width() / 2, h + 1, f"₹{round(h)}",
                    ha="center", va="bottom", fontsize=7.5, fontweight="bold", color=COLOR_ACCEPTED)
        ax.legend(fontsize=8)
    else:
        ax.text(0.5, 0.5, "No matched rides yet", ha="center", va="center",
                transform=ax.transAxes, fontsize=9, color="#64748b")

    ax.set_title("Rider Fare: Alone vs. Sharing (INR)",
                 fontsize=10, fontweight="bold", color=COLOR_SLATE, pad=10)
    ax.set_ylabel("INR (₹)", fontsize=8.5)
    ax.grid(axis="y", linestyle=":", alpha=0.6)

    plt.tight_layout()
    return fig
