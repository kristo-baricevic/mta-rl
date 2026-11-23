"""Two-platform preferences from published terminal occupation intervals.

Overlapping scheduled stays get opposite platforms. For each connected group,
choose the assignment with lower total predicted arrival lateness. These are
preferences only; the simulator retains physical checks and a free-platform
fallback. Groups requiring more than two platforms are explicitly left unplanned.
"""
def plan_platforms(rows):
    rows=sorted(rows,key=lambda r:(r['arrival_s'],r['instance_id']))
    by_id={r['instance_id']:r for r in rows}
    assert len(by_id)==len(rows)
    graph={k:set() for k in by_id};active=[]
    for row in rows:
        assert row['departure_s']>row['arrival_s']
        active=[a for a in active if a['departure_s']>row['arrival_s']]
        for other in active:
            graph[row['instance_id']].add(other['instance_id'])
            graph[other['instance_id']].add(row['instance_id'])
        active.append(row)
    plan={};unsupported=[];visited=set()
    for row in rows:
        root=row['instance_id']
        if root in visited:continue
        colors={root:0};queue=[root];conflict=False
        while queue:
            node=queue.pop();visited.add(node)
            for other in sorted(graph[node]):
                if other in colors:
                    if colors[other]==colors[node]:conflict=True
                else:colors[other]=1-colors[node];queue.append(other)
        if conflict:
            unsupported.append(sorted(colors));continue
        orientation=min([0,1],key=lambda flip:(sum(by_id[k]['costs'][color^flip] for k,color in colors.items()),flip))
        plan.update({k:color^orientation for k,color in colors.items()})
    return plan,unsupported
