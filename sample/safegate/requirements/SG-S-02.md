## SG-S-02
```qtc-req
id: SG-S-02
level: software
title: Every evidence file is bound to the exact source commit and binary hashes it was produced from; a mismatch invalidates the pack
status: approved
verifies_via: T-09
verification_method: artifact
```
Every safety-case evidence file shall be bound to the exact source commit
and binary hashes it was produced from; a mismatched hash shall invalidate
the pack.
