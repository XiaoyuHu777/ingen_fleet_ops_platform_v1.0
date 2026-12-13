# Week 8 decision log
## What counts as a successful rollback?

I chose to end the rollback timer when the Registry receives the last required healthy heartbeat for the baseline. In the capstone I wanted someone watching the demo to be able to answer two questions from the same record. Which robots actually ran the candidate? When did the last affected robot return to the approved version?

The simplest timer would start with the controller’s decision and stop when it finishes writing the old desired state. That makes a useful measurement of database work. It also gives a reassuringly short answer when a robot is disconnected and still running the failing version. At the other extreme, I could time the Grafana display. That would include the scrape interval, dashboard refresh and the moment I happened to look at the screen. Two people watching the same recovery could report different results.

I used the controller audit history instead. The first accepted degraded heartbeat starts the clock. An assignment asks a robot to change versions. I count recovery only after a newer heartbeat reports the expected digest and healthy status. The drill checks the sequence number against the restore command and compares the elapsed time reconstructed from the events with the controller’s result. It also checks the other nineteen robots. A final count of twenty healthy baselines by itself would hide whether the failed rollout had reached one robot or the entire fleet.

This decision shaped the live demonstration. In the first trial a healthy candidate advances through one, five and twenty robots. I restart the controller at the second stage to check that it remembers the assignments. The next trial uses a fresh cohort. The same detector weights sit behind two separately signed manifests. I introduce a health regression only on the first robot running the candidate. Keeping the model constant makes the recovery evidence easier to interpret. The earlier low-light experiment answers a separate question about accuracy before deployment.

I kept the timing definition, the audit record and the replay command together in the handoff. The main limitation is that the server cannot see a fault until a heartbeat arrives. On a real robot I would also measure the time between the device detecting a problem and the server receiving it. That interval could dominate recovery on an intermittent link.

[Replay instructions](../week-08/W08_Demo_Guide.md) · [Recorded results](../week-08/README.md) · [Audit reconstruction](../sim/rollout_audit.py)
