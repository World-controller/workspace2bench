"""Use comparable USGS moment magnitudes; retain observed earthquake events."""
import csv

EVENT_TYPE = 'earthquake'
MAG_TYPE = 'mww'


def clean(config):
    rows, raw = [], 0
    with open('data/observations.csv', newline='') as stream:
        for row in csv.DictReader(stream):
            raw += 1
            if row['type'] != EVENT_TYPE or row['magType'] != MAG_TYPE:
                continue
            if row['net']!='us' or row['magSource']!='us' or row['locationSource']!='us':
                continue
            if int(row['time'][:4]) != config['year']:
                continue
            rows.append({'id': row['id'], 'magnitude': float(row['mag']), 'depth_km': float(row['depth'])})
    return rows, {'raw_rows': raw, 'retained_rows': len(rows), 'dropped_rows': raw-len(rows)}
