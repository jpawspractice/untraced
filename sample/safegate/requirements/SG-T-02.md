## SG-T-02
```qtc-req
id: SG-T-02
level: software
title: Every MsgSend is TimerTimeout-bounded and returns ETIMEDOUT; a late reply's ESRCH is the expected signature of a timed-out client
status: approved
verifies_via: T-06
verification_method: target-timing
```
The client shall bound every `MsgSend()` with `TimerTimeout()` armed with
both `_NTO_TIMEOUT_SEND | _NTO_TIMEOUT_REPLY`, called as the immediately
preceding kernel call, and shall return `ETIMEDOUT` rather than block
indefinitely. If the server delays a reply beyond the client timeout, the
server shall treat a late `MsgReply()` failing with `ESRCH` as the expected
signature of a timed-out client, not as a server fault. This guarantee
applies to the gateway's own server, whose channel is created with
`ChannelCreate(0)`; against a server whose channel carries
`_NTO_CHF_UNBLOCK`, timeout behaviour is server-mediated, not
client-guaranteed.
