## SG-S-03
```qtc-req
id: SG-S-03
level: software
title: The project's secpol policy is present, compiles, and its compiled form ships in the image
status: approved
verifies_via: T-10
verification_method: policy-compilation
```
The project's secpol policy source shall be present in the repository,
shall compile successfully with `secpolcompile`, and the compiled
`secpol.bin` shall be present in the shipped QNX image (verified against
the image inventory). This requirement evidences policy presence,
compilation, and shipment only; it does not by itself evidence runtime
enforcement.
