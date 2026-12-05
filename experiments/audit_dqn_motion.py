"""Read-only instrumentation at the action-to-physical-motion boundary."""
from collections import Counter
from rl_environment import SPEEDS

class MotionAudit:
    def __init__(self,env,requested):
        self.env=env;self.requested=set(requested);self.actions={}
        self.counts=Counter();self.distance=Counter();self.samples=[]
        self.max_cap_error=0.;self.violations=0
        rolling=env.sim.engine.rolling
        self.original=rolling.advance
        rolling.advance=self.advance

    def advance(self,dt):
        rolling=self.env.sim.engine.rolling;before={}
        for vehicle,state in rolling.states.items():
            label=state['task'].label
            if not label.startswith('service:'):continue
            trip=label[8:].rsplit(':',1)[0]
            if trip not in self.requested:continue
            action=self.actions.get(trip)
            if action is None:raise AssertionError('Service motion without a current model action')
            expected=state['route'].segments[0]['speed_cap_m_s']*SPEEDS[action]
            error=abs(state['cap']-expected);self.max_cap_error=max(error,self.max_cap_error)
            if error>1e-8 or not state.get('dynamic_cap'):self.violations+=1
            before[vehicle]=(action,state['x'],state['speed'],state['cap'],label)
        updates=self.original(dt)
        for vehicle,x,speed in updates:
            if vehicle not in before:continue
            action,oldx,oldspeed,cap,label=before[vehicle]
            self.counts[action]+=1;self.distance[action]+=x-oldx
            if len(self.samples)<100 and (len(self.samples)<10 or action!=4):
                self.samples.append(dict(time_s=self.env.sim.engine.now,vehicle_id=vehicle,
                    label=label,action=action,applied_cap_m_s=cap,speed_before_m_s=oldspeed,
                    speed_after_m_s=speed,distance_m=x-oldx,interval_s=dt))
        return updates

    def report(self):
        return dict(scope='Scored-trip rolling mainline motion only; terminal and yard movements excluded.',
            physical_steps_by_action=dict(self.counts),distance_m_by_action=dict(self.distance),
            maximum_requested_applied_cap_difference_m_s=self.max_cap_error,
            cap_or_dynamic_control_violations=self.violations,samples=self.samples)
