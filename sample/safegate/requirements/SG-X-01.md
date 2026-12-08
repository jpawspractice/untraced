## SG-X-01
```qtc-req
id: SG-X-01
level: software
title: Watchdog detects a missed heartbeat within 500 ms and restarts the server so new requests succeed; in-flight clients receive an error, never hang
status: approved
verifies_via: T-07
verification_method: target-fault
```
The watchdog shall detect a missed server heartbeat within 500 ms of the
last expected beat. If the server process terminates, in-flight clients
shall receive an error (not hang), and the watchdog shall restart the server
so that new requests succeed.
