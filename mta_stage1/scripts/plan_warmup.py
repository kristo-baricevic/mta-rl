"""Advance the initialized physical railway under the existing timetable rule."""
from rail_environment import RailEnvironment
from controller_interface import FollowTimetable


def warmup(motion):
    sim=motion.sim;start=getattr(sim,'start',sim.engine.now)
    if start<=sim.engine.now:return
    cutoff=sim.cutoff;sim.cutoff=start
    service_motion=sim.engine.service_motion;sim.engine.service_motion=None
    view=RailEnvironment();view.sim=sim;view.passengers=motion.passengers
    view.generation=1;view.sequence=0;view._durations={};view._batch=None;view.action_trace=[];view._last_actions={}
    controller=FollowTimetable()
    try:
        while sim.engine.now<start:
            if motion.passengers:
                pending={task.label[8:].rsplit(':',1)[0]:4 for task,age in sim.engine.pending.values()
                    if task.label.startswith('service:')}
                motion.passengers.prepare(pending);view._batch=None
            view.step(controller.act(view.decisions()))
    finally:
        sim.cutoff=cutoff;sim.engine.service_motion=service_motion
    # Advance the stop-order cursor, without giving training credit for warm-up.
    for row in sim.stops:
        trip=row['instance_id'];index=motion.progress.get(trip,0)
        if row['stop_id']!=motion.expected(trip)[index]['stop_id']:raise AssertionError('Warm-up stop order differs')
        motion.progress[trip]=index+1
    motion.stop_cursor=len(sim.stops)
    motion.finished={trip for trip,r in sim.records.items() if r['arrival_s'] is not None}
    motion.move_cursor=len(sim.engine.moves)
    if motion.passengers:motion.passengers.begin_scoring(start)
