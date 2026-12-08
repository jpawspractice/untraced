## SG-F-03
```qtc-req
id: SG-F-03
level: software
title: Client detects a stale sensor and raises STALE instead of forwarding the last value as fresh
status: approved
verifies_via: T-03
verification_method: target-functional
```
The client shall detect a stale sensor (no new reading for more than 2 s)
and shall raise a `STALE` status instead of forwarding the last value as
fresh.
