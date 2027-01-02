# Start here

DVM Manager is a web page that installs, sets up and troubleshoots a Digital Voice Modem (DVM) radio system. You install it first. It installs everything else.

## The pieces

| Piece | What it does |
|---|---|
| **dvmhost** | Runs the radio board: a hotspot, a repeater, or a V.24 link to a station. |
| **FNE** | The network core. Every site connects to it, and it passes calls between them. |
| **KMF** | Holds the encryption keys and sends them to radios. DVM builds it into the FNE. |
| **Bridge** | Ties a talkgroup to analog audio. |
| **Patch** | Ties two talkgroups together. |
| **DVM Manager** | This page. One runs on every machine. |
| **DVM Suite** | One DVM Manager that also looks after the others. |

## One site

Use one machine for all of it. Choose a radio board and leave **Run the FNE and KMF here** ticked. You do not need the suite.

## Several sites

1. Put the FNE and KMF on a machine that is always on and easy to reach, such as a server. It needs no radio.
2. Put DVM Manager on each site's Pi. Pick the radio board and untick the FNE.
3. Make one machine the suite, so you can run them all from one page.

## Where to go next

1. Install on a Pi or a server.
2. Get clean voice.
3. Do your first rekey.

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
| **DEC** and **HEX** | Two ways to write the same number. DVM Manager always shows both, and every ID box comes as a pair. Type in either one. |
| **RSI** | The ID used for rekeying. For a radio, it must equal the radio ID. |
| **OTAR** | Over-the-air rekeying. |
| **Check value** | A short fingerprint. If two check values match, the keys match. |
| **Error rate** | The share of bits that arrived wrong. Under 1% is good. |
| **Peer** | DVM's word for anything that logs in to the FNE. |

The radio software is [DVMProject](https://github.com/DVMProject)'s work. DVM Suite is separate and unofficial.

DVM is for hobby use. Its authors say it must never be used for public safety or life safety.
