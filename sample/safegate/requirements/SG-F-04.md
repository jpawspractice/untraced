## SG-F-04
```qtc-req
id: SG-F-04
level: software
title: Gateway logs every rejection, timeout and restart to slog2 with its requirement ID in the tag
status: approved
verifies_via: T-04
verification_method: target-functional
```
The gateway shall log every rejected reading, timeout, and restart to
`slog2` with its requirement ID in the log tag.
