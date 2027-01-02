# Start here

DVM Manager is a web page that installs, sets up and troubleshoots a Digital Voice Modem (DVM) radio system. You install it first, on every machine. Then you pick what each machine should do under **Applications**.

## The pieces

| Piece | What it does | DVM's own name |
|---|---|---|
| **DVM Manager** | This page. It runs on every machine, installs the applications below, and keeps them updated. | |
| **DVM Center** | A DVM Manager that also manages the others. Any machine can be promoted to it, alone or next to other applications. | |
| **DVM-FNE** | The core. Every site, console and application connects to it, and it decides where each call goes. | `dvmfne` |
| **DVM-Host** | Runs a radio board: a hotspot, a repeater, or a station over V.24. | `dvmhost` |
| **DVM-EKC** | Key management: keeps encryption keys and gives them to radios over the air. Optional. | The KMF inside `dvmfne` |
| **DVM-Bridge** | Connects a talkgroup to analog audio. | `dvmbridge` |
| **DVM-Patch** | Ties two talkgroups together. | `dvmpatch` |

DVM builds its KMF into the FNE, so DVM-EKC needs DVM-FNE on the same machine. Other DVMProject software, such as its dispatch console, is listed under **Applications**, **Works with**, with how each one connects.

## One site

Use one machine for all of it: add DVM-FNE, then DVM-Host. Add DVM-EKC if your radios are encrypted. You do not need DVM Center.

## Several sites

1. Put DVM-FNE on a machine that is always on and easy to reach, such as a server. It needs no radio.
2. Put DVM Manager on each site's Pi, and add DVM-Host there.
3. Make one machine the DVM Center, so you can run them all from one page.

## Where to go next

1. Install on a Pi or a server.
2. Get clean voice.
3. Do your first rekey, if you use encryption.

## Words you will see

| Word | Meaning |
|---|---|
| **NAC** | A code on every P25 transmission. The radio and the site must match. The usual default is 659 dec (293 hex). |
| **Talkgroup** | A group of radios that hear each other. |
| **Radio ID** | The number that identifies one radio. |
| **TEK**, or voice key | The key that scrambles voice. |
| **UKEK** | A key that belongs to one radio. It protects new voice keys on their way there. |
| **Key ID** | A label for a key, such as 1001 dec (3E9 hex). It is not secret. |
| **CKR** or **SLN** | The slot a key sits in, such as 1001 dec (3E9 hex). |
| **DEC** and **HEX** | Two ways to write the same number. DVM Manager shows both for key IDs, CKRs, NACs, talkgroups and the KMF ID, and those boxes come as a pair. Type in either one. Radio IDs are decimal only, because every tool uses decimal for them. |
| **RSI** | The ID used for rekeying. For a radio, it must equal the radio ID. |
| **KMF** | Key management facility. What DVM and the radios call DVM-EKC. |
| **OTAR** | Over-the-air rekeying. |
| **Check value** | A short fingerprint. If two check values match, the keys match. |
| **Error rate** | The share of bits that arrived wrong. Under 1% is good. |
| **Peer** | DVM's word for anything that logs in to the FNE. |

The radio software is [DVMProject](https://github.com/DVMProject)'s work. DVM Manager and DVM Center are separate from it and unofficial.

DVM is for hobby use. Its authors say it must never be used for public safety or life safety.
