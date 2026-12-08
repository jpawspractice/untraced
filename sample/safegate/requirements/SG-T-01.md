## SG-T-01
```qtc-req
id: SG-T-01
level: software
title: Normal request-reply round trip completes within a 50 ms deadline
status: approved
verifies_via: T-05
verification_method: target-timing
```
The client shall complete a normal request–reply round trip within a 50 ms
application deadline, measured with `CLOCK_MONOTONIC`. Measurements are
taken on QNX 8.0 under QEMU and are not a hardware real-time guarantee.
