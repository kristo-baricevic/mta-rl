"""Local passenger work must not scan every unrelated or future journey."""
from collections import Counter
import pickle
from test_journey_passengers import setup


class NoFullScan(dict):
    def values(self):
        raise AssertionError('Repeated whole-day passenger scan')


def test_events_observations_and_scoring_do_not_scan_all_journeys():
    b=setup(count=3,capacity=2)
    b.groups=NoFullScan(b.groups);b.portions=NoFullScan(b.portions)
    b.stop('a','origin',0,0);b.advance(2);b.request('a',2);b.depart('a',2)
    assert b.public_transfers('origin','L')['waiting']==1
    assert b.public_transfers('platform','G')['inbound']==2
    b.arrive('a','transfer',20);b.advance(32)
    b.stop('b','platform',32,32);b.advance(34);b.request('b',34);b.depart('b',34)
    restored=pickle.loads(pickle.dumps(b))
    for bridge in (b,restored):
        bridge.arrive('b','destination',50);bridge.advance(52)
        assert bridge.summary()==dict(requested_passengers=3,completed_passengers=2,
            unfinished_passengers=1,successful_connections=2,person_seconds=156)
        assert bridge.public_transfers('platform','G')['in_transit']==0


def test_indexes_match_independent_counts_after_every_event_and_split():
    b=setup(count=3,capacity=2)
    b.stop('a','origin',0,0);b.arrive('a','transfer',20);b.stop('b','platform',32,32)
    for time in (0,1,2):b.advance(time);b.audit_counts()
    b.request('a',2);b.depart('a',2)
    for time in (20,21,22,31,32,33,34):b.advance(time);b.audit_counts()
    b.request('b',34);b.depart('b',34)
    b.arrive('b','destination',50)
    for time in (50,51,52,80):
        b.advance(time);b.audit_counts()
        expected=Counter()
        for p in b.portions.values():expected[p.root]+=p.count
        assert expected==Counter({g.id:g.count for g in b.groups.values()})


def test_warmup_scoring_excludes_existing_passengers():
    b=setup();b.advance(1);b.begin_scoring(1)
    b.stop('a','origin',2,2);b.advance(4);b.request('a',4);b.depart('a',4)
    b.arrive('a','transfer',20);b.stop('b','platform',32,32);b.advance(34)
    b.request('b',34);b.depart('b',34);b.arrive('b','destination',50);b.advance(52)
    b.audit_counts()
    assert b.summary()==dict(requested_passengers=0,completed_passengers=0,
        unfinished_passengers=0,successful_connections=0,person_seconds=0)
