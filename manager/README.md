# DVM Manager

A web page that installs, sets up and troubleshoots a [DVMProject](https://github.com/DVMProject) radio system. Install it first. Then pick what the machine should do, and it installs that: DVM-FNE, DVM-Host, DVM-EKC (key management), DVM-Bridge or DVM-Patch, with as many bridges and patches as you like. It has a dispatch console in the browser, radio commands by name, nested groups of radios, talkgroups and keys, and bulk actions on all three. Any machine can also be promoted to **DVM Center**, which manages the others.

Built on DVMProject's work, but separate from it and unofficial. See [CREDITS.md](../CREDITS.md).

**State of testing:** passes its tests against the real DVM programs, with a pretend radio. On a Raspberry Pi 4 with an MMDVM dual hat and an APX 8000, an over-the-air rekey delivers an AES-256 voice key, and the radio talks with it.

## Install

On 64-bit Raspberry Pi OS, Debian or Ubuntu:

```bash
sudo apt install -y git
git clone -b dvm-manager https://github.com/megahertzok/dvm-suite
cd dvm-suite/manager
sudo ./install.sh
```

It prints an address and a setup code. Open the address and follow the page. Full steps are in [Install on a Pi or server](guides/02-install.md).

## Guides

| Guide | Covers |
|---|---|
| [Start here](guides/01-start-here.md) | The pieces, how to lay out one site or many, and the words |
| [Install](guides/02-install.md) | First machine to finished setup |
| [Get clean voice first](guides/03-clean-voice.md) | Board check, tuning, calibration |
| [Your first rekey](guides/04-first-rekey.md) | Keys, keyloader, codeplug, and the rekey itself |
| [Rekey over IP](guides/05-rekey-over-ip.md) | For radios with a KMF IP address |
| [Keys](guides/06-keys.md) | Changing keys, lost radios, how keys are protected |
| [When something is wrong](guides/07-troubleshoot.md) | Reading Overview, logs, and unidentified messages |
| [V.24](guides/08-v24.md) | Quantar and GTR |
| [Several machines](guides/09-suite.md) | DVM Center, adding machines, moving the FNE |
| [Bridges, patches and dispatch](guides/10-bridge-patch.md) | Analog audio, linking talkgroups, and the console in the browser |
| [Talkgroups and sites](guides/11-network.md) | Talkgroups, sites, other networks, direct commands |
| [Integrations](guides/12-integrations.md) | MQTT, syslog and the API |
| [Updates](guides/16-updates.md) | The page, the DVM programs and the hat firmware |
| [Remote access](guides/17-remote.md) | Your own web address, and passkeys |
| [What it cannot do yet](guides/13-limits.md) | Known gaps |
| [Check a deployment](guides/14-check-deployment.md) | Grade a setup, and get help from a person or an AI |

## What it may do on your machine

The web page runs as its own user, not as root. Its sudo rule allows only these:

- start, stop and restart the four DVM programs
- run the fixed jobs in [dvm-job](dvm-job): install or update DVM, update DVM Manager, flash the hat, free the Pi's serial port, turn the Cloudflare tunnel on or off, and reboot

The FNE gets one network right so it can make its tunnel for rekeying over IP.

## Tests

```bash
python3 tests/test_job.py
python3 tests/test_tracker.py
python3 tests/test_reset.py
python3 tests/test_board.py
python3 tests/test_live.py  /folder/with/dvm-programs
python3 tests/test_remote.py /folder/with/dvm-programs
sudo python3 tests/test_suite.py /folder/with/dvm-programs /path/to/radio
```

`tests/radio.cpp` is the pretend radio. Its first lines say how to build it.

For how the code fits together, read [AGENTS.md](AGENTS.md).
