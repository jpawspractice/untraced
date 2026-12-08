## SG-X-03
```qtc-req
id: SG-X-03
level: software
title: A delayed or unavailable service never causes the client to report a fabricated successful reading
status: approved
verifies_via: T-08
verification_method: target-fault
```
A delayed or unavailable service shall never cause the client to report a
fabricated successful reading. The client shall report only typed results —
`OK`, `TIMEOUT`, `STALE`, or `ERROR` — and shall report `OK` only when a
real reply was received.
