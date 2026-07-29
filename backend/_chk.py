import json, urllib.request
d = json.load(urllib.request.urlopen("http://localhost:8000/api/weekly-grid?centerId=6825aaa0d6f864397d730519&division=physio&window=14"))
row = next(r for r in d['consultantSchedule'] if r['time'] == '07:00')
c = row['cells']['0']
print('Mon 7:00 cons cell keys:', sorted(c.keys()))
print('  past occ:', c['occupancyPct'], c['numerator'], '/', c['denominator'])
print('  future occ:', c.get('futureOccupancyPct'), c.get('futureNumerator'), '/', c.get('futureDenominator'))
print('  consultants (name / futureOcc / pastOcc / isFutureFree / isFree):')
for e in c['consultants']:
    print('   ', e['name'], '| F', e.get('futureOccupancyPct'), '| P', e['occupancyPct'], '| ff', e.get('isFutureFree'), '| pf', e['isFree'])

# customer side future check
crow = next(r for r in d['schedule'] if r['time'] == '07:00')
cc = crow['cells']['0']
print('\nMon 7:00 customer cell keys:', sorted(cc.keys()))
print('  future:', cc.get('futureOccupancyPct'), cc.get('futureNumerator'), '/', cc.get('futureDenominator'), 'futureCount', cc.get('futureCount'))
fut = [p for p in cc['patients'] if (p.get('futureBookings') or 0) > 0]
print('  patients with future bookings:', [(p['patientName'], p['futureBookings'], p.get('futureOccupancyShare')) for p in fut])
