# Week 6 Decision Log

I chose to make an accepted heartbeat the evidence that a robot changed
versions. A desired-state assignment records what I asked the robot to run.
The robot still has to download the signed artifact, check its safety window,
activate the model and report what it is running. I stored those two events
separately in the rollout audit. This gave the controller an explicit basis
for advancing a wave and gave the operator something concrete to check when
an assignment had gone out but a robot was still on the old version.

My first alternative was to record only stage transitions and read the most
recent version from the Registry. That would have kept the audit small, but
the latest heartbeat overwrites the previous one. After a rollback, I would
have lost the evidence of which robots ever ran the candidate. I also
considered treating the assignment itself as the switch time. A Fari robot
can defer activation while it is busy, so that approach could report a
successful upgrade while the robot was still running the baseline.

I used PostgreSQL for both the stage state and the audit. The controller
records a robot's last accepted sequence when it issues a command and waits
for a newer report before counting that robot as updated. The assignment and
its audit entry commit in the same transaction. The restart check at the
25 percent stage can therefore look for duplicate target assignments in the
audit and compare them with the intended count. The same distinction matters
on rollback. Returning the desired digest to the baseline is the start of
recovery. The affected robots' baseline heartbeats supply the completion
evidence.

There is a cost to saving observations. The audit grows with the number of
heartbeats during active rollouts. I kept the observation to the robot ID,
sequence, timestamp, version and the health fields the controller uses. This
is enough to reconstruct the last confirmed version at a given time and to
link it to the stage decision. If a robot disconnects, the audit can bound
what I observed before it went offline. I cannot infer the exact time of a
local model switch between two reports. That distinction made the measured
rollout and rollback results easier to explain and repeat.
