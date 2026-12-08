## SG-F-02
```qtc-req
id: SG-F-02
level: software
title: Server rejects a malformed message with MsgError(EINVAL) and stays responsive
status: approved
verifies_via: T-02
verification_method: target-functional
```
The server shall reject a malformed message (wrong type or short payload)
with `MsgError(EINVAL)` and shall remain responsive to the next valid
reading.
