"""Explicit read-only acquisition of USGS-produced public-domain observations."""
import csv, hashlib, io, json, urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parent
POLICY='https://www.usgs.gov/faqs/are-usgs-reportspublications-copyrighted'
POLICY_TEXT='''USGS original policy excerpt, retrieved 2026-12-27 via public official page:
https://www.usgs.gov/faqs/are-usgs-reportspublications-copyrighted

USGS-authored or produced data and information are considered to be in the U.S. public domain and can be freely used without permission. All we ask is that you acknowledge the USGS as the source.

While the content of most USGS webpages is in the U.S. public domain, not all information, illustrations, or photographs on our site are. Some non-USGS photographs, images, and/or graphics that appear on USGS websites are used by the USGS with permission from the copyright holder. These materials are generally marked as being copyrighted. To use these copyrighted materials, you must obtain permission from the copyright holder under the copyright law.

Scope of this snapshot: numerical USGS-origin NEIC event parameters (net/locationSource/magSource all us), and NWIS daily mean discharge collected by agency USGS. No imagery, logos, third-party products, or private data included. This is a public-domain notice, not a new license granted by Workspace2Bench.
'''
URLS={
 'river-daily-2020.json':'https://waterservices.usgs.gov/nwis/dv/?format=json&sites=01646500,09380000,01578310&startDT=2020-01-01&endDT=2020-12-31&parameterCd=00060&siteStatus=all'}
for year in (2020,2021,2022):
 URLS['earthquakes-'+str(year)+'.csv']='https://earthquake.usgs.gov/fdsnws/event/1/query?format=csv&contributor=us&starttime='+str(year)+'-01-01&endtime='+str(year)+'-12-31T23:59:59&minmagnitude=6&orderby=time-asc'
def fetch(item):
 name,url=item
 with urllib.request.urlopen(url,timeout=60) as r:data=r.read(3000001)
 if len(data)>3000000 or not data:raise ValueError('source size invalid')
 original_sha=hashlib.sha256(data).hexdigest();original_bytes=len(data);excluded=0
 if name.endswith('.csv'):
  rows=list(csv.DictReader(io.StringIO(data.decode())))
  selected=[r for r in rows if r['net']=='us' and r['locationSource']=='us' and r['magSource']=='us']
  if not selected:raise ValueError('no exclusively USGS-origin events')
  excluded=len(rows)-len(selected)
  output=io.StringIO();writer=csv.DictWriter(output,fieldnames=list(rows[0]),lineterminator='\n');writer.writeheader();writer.writerows(selected);data=output.getvalue().encode()
 else:
  streams=json.loads(data)['value']['timeSeries']
  if len(streams)!=3 or any(s['sourceInfo']['siteCode'][0]['agencyCode']!='USGS' for s in streams):raise ValueError('non-USGS water source')
 return name,url,data,original_sha,original_bytes,excluded
if __name__=='__main__':
 if (ROOT/'sources.json').exists():raise SystemExit('refusing to overwrite acquired snapshots')
 with ThreadPoolExecutor(max_workers=4) as pool:payloads=list(pool.map(fetch,URLS.items()))
 manifest={'license':'LicenseRef-USGS-Public-Domain','redistribution_allowed':True,'policy_url':POLICY,
           'retrieved_at':datetime.now(timezone.utc).isoformat(),'attribution':'U.S. Geological Survey; NEIC/ComCat and NWIS Water Data for the Nation','files':{}}
 for name,url,data,upstream_sha,upstream_bytes,excluded in payloads+ [('USGS_PUBLIC_DOMAIN.txt',POLICY,POLICY_TEXT.encode(),None,None,0)]:
  (ROOT/name).write_bytes(data)
  manifest['files'][name]={'url':url,'bytes':len(data),'sha256':hashlib.sha256(data).hexdigest(), 'upstream_response_sha256':upstream_sha, 'upstream_response_bytes':upstream_bytes, 'excluded_non_usgs_origin_rows':excluded, 'transformation':'CSV snapshots retain only net/locationSource/magSource=us; numerical values unchanged. Water JSON unchanged.'}
 (ROOT/'sources.json').write_text(json.dumps(manifest,indent=2)+'\n')
 print(json.dumps({n:len(d) for n,u,d,h,b,e in payloads}))
