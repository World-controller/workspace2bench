"""Repair declared cleaning constants; all other executable code is fixed."""
import csv
from datetime import date

APPROVED_ONLY = True
FLOW_FACTOR = 0.028316846592


def clean(config):
    rows, raw = [], 0
    with open('data/observations.csv', newline='') as stream:
        for row in csv.DictReader(stream):
            raw += 1
            if row['site'] != config['site']:
                continue
            day = date.fromisoformat(row['date'])
            value = float(row['discharge_cfs'])
            if day.year != config['year'] or value < 0:
                continue
            if APPROVED_ONLY and 'A' not in row['qualifier'].split(','):
                continue
            rows.append({'date': day.isoformat(), 'flow_m3s': value * FLOW_FACTOR})
    rows.sort(key=lambda row: row['date'])
    return rows, {'raw_rows': raw, 'retained_rows': len(rows), 'dropped_rows': raw-len(rows)}
