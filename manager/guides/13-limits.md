# What it cannot do yet

## Not tested yet

- A radio confirming that it switched to its new keys. It has taken them and talked with them.
- V.24 stations.

## Not built yet

- Listening with an SDR and naming what it hears.
- DVM-EKC on a machine of its own. DVM builds its KMF into the FNE, so they live together for now.
- Installing other DVMProject software, such as its dispatch console. **Applications**, **Works with** says how each one connects.
- Flashing boards on USB, or any hat with a 12.288 MHz oscillator.
- More than one sign-in, and alerts by email or phone.

## DVM's own limits

- The KMF only sends AES-256 keys.
- One keyset per key. Motorola radios can hold two per CKR and switch between them; DVM's key file and KMF know nothing of a second one, so a changeover here only means start using what you just got.
- No Key Loss Key and no group rekey: every radio is rekeyed on its own, under its own UKEK.
- The released DVM never sends radio check, page or inhibit on a conventional channel, its KMF never starts a rekey, a simplex site never acknowledges an emergency alarm, and nothing tells a radio its update is over. DVM programs builds 7 to 10 from DVM Manager do all of that.
- The console in the browser is for conventional talkgroups on this machine's FNE. It is not a trunking console.

## Getting help with DVM itself

DVM's notes say their team does not troubleshoot settings that an AI tool wrote or changed. DVM Manager was written with AI help and it writes DVM's settings files. If you ask the DVM community for help, tell them that.
