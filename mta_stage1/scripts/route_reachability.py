"""Independent yes/no timetable check; does not select experimental itineraries.

Work backwards from a destination to find the latest possible FIRST boarding
time at each origin. This deliberately has no DQN, route-choice tie-breaks,
destination profiles, or path pruning from the production router.
"""
from collections import defaultdict
from itertools import groupby
import heapq,math


class Reachability:
    def __init__(self,trips,complexes,links):
        self.platforms=sorted(complexes);self.index={p:i for i,p in enumerate(self.platforms)}
        self.origins=defaultdict(list)
        for p,c in complexes.items():self.origins[c].append(self.index[p])
        reverse=defaultdict(list)
        for link in links:
            reverse[self.index[link['to_platform']]].append((self.index[link['from_platform']],link['walking_s']))
        self.reverse_walks=[]
        for p in range(len(self.platforms)):
            distance={p:0.};pending=[(0.,p)]
            while pending:
                d,q=heapq.heappop(pending)
                if distance[q]!=d:continue
                for r,w in reverse[q]:
                    if d+w<distance.get(r,math.inf):
                        distance[r]=d+w;heapq.heappush(pending,(d+w,r))
            self.reverse_walks.append(tuple(distance.items()))
        connections=[]
        for trip in trips:
            for a,b in zip(trip['stops'],trip['stops'][1:]):
                connections.append((a['departure_s'],b['arrival_s'],self.index[a['platform']],self.index[b['platform']]))
        self.batches=[tuple(rows) for _,rows in groupby(sorted(connections,reverse=True),key=lambda r:r[0])]

    def latest_boarding(self,destination):
        ready=[-math.inf]*len(self.platforms);board=[-math.inf]*len(self.platforms)
        # Arrival must be by train, not an unmodeled walk into the destination.
        for p in self.origins[destination]:ready[p]=math.inf
        for batch in self.batches:
            changed=True
            while changed:
                changed=False
                for dep,arr,a,b in batch:
                    if arr>ready[b]:continue
                    board[a]=max(board[a],dep)
                    for p,w in self.reverse_walks[a]:
                        if dep-w>ready[p]:ready[p]=dep-w;changed=True
                # Positive-duration legs cannot feed each other at one departure.
                if all(arr>dep for dep,arr,_,_ in batch):break
        # Origin access begins on a platform in the specified complex. Do not
        # accidentally permit an initial walk to a different station complex.
        return {c:max(board[p] for p in places) for c,places in self.origins.items()}
