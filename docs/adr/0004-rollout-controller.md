# ADR 0004 Durable rollout decisions and health comparisons

Status: Accepted for the Week 6 local platform.

## Keep execution state in PostgreSQL

The Registry and the rollout controller are separate processes over the same
database. The controller materializes the selected robot IDs at creation and
stores stage deadlines, per-robot assignment markers, the effective policy,
and the pre-rollout health baseline. The worker advances the rollout from that
state after restart. Holding a PostgreSQL session advisory lock on a dedicated
connection elects one worker for the lifetime of that connection. The worker
commits between ticks and holds no idle transaction. A standby can acquire
the lock after a disconnected leader. Each mutation also uses a transaction
advisory lock shared with manual Registry desired-state writes. Robot sets may
be disjoint, but overlapping active rollouts are rejected and the Registry
reserves desired-state writes for participating robots until the rollout ends.

An in-memory timer would lose the current stage, assignments and observed
health on restart. A separate queue or cache would add another recovery path
before the control plane could decide whether an assignment had already
committed. Using one transaction for a stage decision, its desired-state
changes and its audit events allows safe retries with the assignment markers
still available. PostgreSQL is the supported runtime. SQLite exercises
deterministic state logic and repository integration in local tests.

## Compare accepted robot observations

The stage percentages describe cumulative coverage of the selected set. Round
up at each threshold, so a 20-robot set yields 1, 5 and 20, with 1, 4 and 15 new
assignments. Operators can restrict the selection by platform, site or cohort.
Safety checks use a fresh heartbeat, its safety flag and the Registry's
window. A robot that cannot update remains pending within the stage.

Use accepted heartbeats after the current stage begins and after a robot's
assignment barrier for the updated cohort. Compare with robots still running
the baseline. Save a real, sufficiently sampled baseline before the first
assignment so the last stage can compare against it when live control empties.
Missing samples or unavailable counter deltas block a passing decision.
Cohort p95 is the nearest-rank p95 of reported inference latencies. Error rate
uses positive or zero counter deltas per heartbeat sequence increment, skipping
counter resets. Detection rate averages the reported synthetic fixture rates.

The default policy in `policy/rollout.yaml` requires three samples per robot
and a 20-second observation window. The 15-second heartbeat freshness budget
allows several missed simulator heartbeats before declaring a robot stale.
The controller checks a 15% latency increase and a 0.10 error increase per
heartbeat interval, allows a 0.10 drop in synthetic detection rate, and uses
zero increase in smoke-test failures or missing heartbeat fraction. These
thresholds are the local regression policy for controlled fixture inference.
The first fresh degraded report or new smoke failure can halt further exposure
before the observation window closes. The effective policy is persisted per
rollout so restart and audit use the same values.

`max_in_flight` limits the number of issued candidate assignments awaiting
confirmation within a rollout. Its default is two. A slot opens only after
the Registry has accepted a fresh heartbeat reporting the candidate digest
with a sequence and receipt time later than the assignment. The limit leaves
the configured cumulative stage sizes intact. The bake starts once all
robots in the stage report the candidate. Allow enough stage timeout for the
expected number of waves, download duration, and heartbeat cadence. Raise
the limit only after measuring Registry memory and transfer capacity.

## Recover without guessing the running version

Record desired assignments and observations as separate audit events. A
command proves intent. A subsequent accepted heartbeat proves what the robot
reported at that time. The observations use Registry receipt time, a robot
UUID, sequence, current and previous digests, and limited health fields.
PostgreSQL enforces append-only audit storage. Replay walks the events by
receipt time and durable row ID. Periods without heartbeat evidence remain
unknown after the freshness window.

On a health breach, stop new assignments and restore baseline desired state
for every robot that could have received the candidate. Agents still enforce
their safety policy. With an intact signed baseline in the other A/B slot,
the agent re-verifies the bundle locally, checks current approval via `HEAD`,
and switches without downloading model bytes again. A rollback is complete
after the affected robots report the baseline. An offline robot, blocked
safety window or unavailable baseline keeps recovery outstanding and visible.

When the controller is down, the Registry and agents can still exchange
heartbeats and reconcile their existing desired state. During a storage
outage, unavailable new bundles cannot be installed. An intact authorized
cached slot can still be used after its Registry check. During a PostgreSQL
outage the controller cannot make or record a decision, and resumes from the
last committed transaction after connectivity returns.

Related decisions and runbooks are linked from the [Week 6 review](../../week-06/README.md).
