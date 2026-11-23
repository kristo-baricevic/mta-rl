"""Offline research fleet assignment; preserves every published trip time."""
def fifo_canarsie(rows):
    fleet=[];result=[]
    for row in sorted(rows,key=lambda r:(r['departure_utc_s'],r['instance_id'])):
        origin=row['origin'];options=[]
        for index,previous in enumerate(fleet):
            end=previous['destination']
            seconds=((300 if end=='L17' else 120) if end==origin else
                     240 if (end,origin)==('L29','L28') else
                     900 if end=='L17' and origin in ['L29','L28'] else None)
            if seconds and previous['arrival_utc_s']+seconds<=row['departure_utc_s']:
                order=previous['arrival_utc_s'] if origin in ['L01','L29'] else -previous['arrival_utc_s']
                options.append((end!=origin,order,index))
        if options:index=min(options)[2]
        else:
            index=len(fleet);fleet.append(None)
            # Existing initial positions/routes remain valid for this timetable.
            assert row['vehicle_id']==f'L{index+1:03d}'
        assigned=dict(row,vehicle_id=f'L{index+1:03d}')
        fleet[index]=assigned;result.append(assigned)
    assert len(fleet)==25
    return result
