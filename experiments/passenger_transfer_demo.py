"""Rebuild the small synthetic transfer examples; never runs the train baseline."""
from dataclasses import asdict
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'mta_stage1/scripts'))
from passengers import PassengerEngine, PassengerGroup, TrainVisit


def clock(seconds):
    seconds += 10 * 3600
    return f'{int(seconds // 3600):02}:{int(seconds % 3600 // 60):02}:{seconds % 60:04.1f}'


def main():
    output = Path(__file__).resolve().parent / 'passenger_transfer_demo'
    output.mkdir(exist_ok=True)
    cases = [
        ('successful_walk', 1, 299, 300, 10, 0),
        ('missed_connection', 1, 50, 60, 10, 0),
        ('two_spaces_five_people', 5, 240, 300, 2, 0),
        ('full_train', 5, 240, 300, 2, 2),
    ]
    lines = ['# Simple passenger transfer examples', '',
             'Synthetic times and capacities, not measured MTA operations. All groups leave the inbound train at 10:00 and walk for two minutes.', '',
             'Boarding and alighting take one second per person. A committed group finishes boarding even if departure is requested meanwhile. New groups cannot start boarding after that request.', '']
    for name, count, opened, departed, capacity, load in cases:
        engine = PassengerEngine()
        engine.add_group(PassengerGroup('people', count, 0, 120, 'platform_B', 'B', 'intended', 'destination'))
        engine.add_train(TrainVisit('intended', 'B', 'platform_B', opened, departed, capacity,
                                   initial_occupancy=load, arrivals=(('destination', departed + 300),)))
        engine.add_train(TrainVisit('next', 'B', 'platform_B', 540, 600, 10,
                                   arrivals=(('destination', 900),)))
        at_first_departure = engine.run(departed)
        final = engine.run(1000)
        result = dict(inputs=dict(groups=[asdict(g) for g in engine.groups.values()],
                                  trains=[asdict(t.visit) for t in engine.trains.values()]),
                      at_first_departure=at_first_departure, final=final,
                      passengers=[asdict(p) for p in engine.portions.values()], timeline=engine.timeline)
        (output / f'{name}.json').write_text(json.dumps(result, indent=2) + '\n')
        lines += [f'## {name.replace("_", " ").capitalize()}', '',
                  f'{count} people; {final["successful_connections"]} catch the intended train; '
                  f'{final["missed_connections"]} miss it. '
                  f'{at_first_departure["states"]["waiting"]} remain on the platform at its departure. '
                  f'All {final["completed_passengers"]} finish their journey by the end of this example.', '',
                  '| Time | What happens | Details |', '|---|---|---|']
        for row in engine.timeline:
            details = ', '.join(f'{k}={v}' for k, v in row.items() if k not in ('time_s', 'event'))
            lines.append(f'| {clock(row["time_s"])} | {row["event"].replace("_", " ")} | {details} |')
        lines.append('')
    (output / 'README.md').write_text('\n'.join(lines))
    print(f'Wrote four transfer examples to {output}')


if __name__ == '__main__':
    main()
