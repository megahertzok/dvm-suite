# For AI assistants helping with a DVM Manager deployment

Someone sent you this file because they are installing, using or fixing DVM Manager. It holds what you need to help correctly. People may read it too.

## How to help

1. **Ask for the deployment check first.** In the app: Help, then Check this deployment, then Copy. It grades the setup against the guides and holds no keys or passwords.
2. **Find the first failure.** Checks run in order, and later ones depend on earlier ones. Do not chase the third problem while the first is open.
3. **Compare what they did with the guide.** If a step was skipped or done differently, say so plainly. Name the guide and the step, and ask them to redo it. Do not guess a workaround for a skipped step.
4. **Verify, do not assume.** Every step below has a check. Ask for its result before you move on.
5. **Say when you do not know.** The section *Not proven yet* lists what nobody has tested. Do not present those as working.
6. **Keep secrets out of the chat.** Never ask for `/etc/dvm`, a key, a password, a join code, a suite code or a load sheet. If one is pasted, tell them to replace it.
7. Be direct and respectful. Skipping a step is common, and the fix is usually quick.

## What it is

| Item | Value |
|---|---|
| Purpose | Web manager for DVMProject (`dvmhost`, `dvmfne`, `dvmbridge`, `dvmpatch`) |
| Language | Python 3 standard library, plus `python3-cryptography`. One HTML page, no build step. |
| DVM version | Pinned to commit `a5ccc5131cc544fb6c427e288cadc7b0f2c72c4c` (2026-11-28), with three fixes. See below. |
| Target | 64-bit Raspberry Pi OS, Debian or Ubuntu, with systemd |
| Web page | HTTPS on TCP 8443, self-signed certificate |
| Runs as | User `dvm`, not root |

## Order of a correct install

| Step | Do | Verify |
|---|---|---|
| 1 | `sudo ./install.sh` from the `manager` folder | `systemctl is-active dvm-manager` prints `active` |
| 2 | Open `https://MACHINE:8443`, enter the setup code, set a password | The setup page appears |
| 3 | Pick the radio side and network side. It builds DVM. | `/var/log/dvm-job/install.log` ends in `JOB OK` |
| 4 | Name, frequency, NAC, serial port, accept the license | Diagnose shows circles, not a setup form |
| 5 | Reboot, if it used a hat on a Pi | `/proc/cmdline` has no `console=serial0` or `console=ttyAMA0` |
| 6 | Sign in again | Diagnose: Keys is not locked |
| 7 | Identify the board. Flash it from **Updates** if it is old | It says DVM firmware, and **Updates** shows the hat up to date |
| 8 | Channel, Calibrate | Error rate under 1% |
| 9 | Add a voice key, then a radio, then load its UKEK by keyloader | Radios says Ready to rekey |
| 10 | Request a rekey from the radio | Rekeying shows each step, ending in the new keys |

The guides in `guides/` cover each step in full.

## Files on a machine

| Path | What it is |
|---|---|
| `/opt/dvm/manager` | This program, owned by root |
| `/opt/dvm/bin` | DVM programs, and `commit` |
| `/etc/dvm` | Settings, owned by `dvm`, mode 700 |
| `/etc/dvm/config.yml` | dvmhost settings |
| `/etc/dvm/fne-config.yml` | FNE settings. The key file password in it reads `SEALED-BY-DVM-MANAGER`. That is correct. |
| `/etc/dvm/key_container.ekc` | Keys, encrypted |
| `/etc/dvm/vault.json` | The key file password, sealed under the sign-in password |
| `/run/dvm/fne-config.yml` | The working copy in memory. `dvmfne` reads this one. |
| `/etc/dvm/history` | Last 15 versions of each file |
| `/var/log/dvm` | DVM logs, and `unidentified.txt` |
| `/var/log/dvm-job` | Install, update, firmware and serial port logs |
| `/var/lib/dvm-firmware` | Hat firmware saved before each flash |
| `/opt/dvm/source` | The folder DVM Manager was installed from, which is where updates come from |

## Ports

| Port | For | Open to |
|---|---|---|
| TCP 8443 | Web page and suite | People who manage it, and joined machines |
| UDP 62031 | Sites logging in to the FNE | Your sites |
| UDP 64414 | KMF over IP | Nobody outside. Radios reach it over the air. |
| TCP 9990, 9991 | DVM's own control ports | This machine only |

## Rules that must hold

If one is broken, fix it before anything else.

- The radio's **RSI equals its radio ID**. DVM drops a rekey message when they differ.
- The **KMF ID** is the same in the radio, the keyloader and DVM Manager. The default is 9999999.
- Each radio has **its own UKEK**, in CKR 61440 or higher. Voice keys go in 61439 or lower.
- Key IDs are **hex**. CKR numbers are **decimal**.
- The KMF sends **AES-256 keys only**.
- A radio must be listed, enabled and allowed to rekey.
- **The radio starts the rekey.** DVM cannot push one.
- Rekeying needs someone to have signed in since the last power-up. Voice does not.
- For IP, the radio's address must match the one under Radios. The FNE refuses it otherwise.
- Only one program may use the board's serial port at a time.

## Mistakes to look for

| Symptom | Usual cause | Confirm by |
|---|---|---|
| Board red on a Pi hat | Skipped the reboot, or the board is not seated | `ls -l /dev/ttyAMA0` and `/proc/cmdline` |
| Firmware red | Stock MMDVM firmware | Channel, Identify the board |
| Radio not heard | Wrong NAC or frequency, or tuning is off | Compare the codeplug with Channel |
| Key messages fail, voice is fine | Error rate over 1% | The error rate on Channel |
| Ready to rekey, but nothing arrives | Data is off for the channel, or the radio is using IP | The log, while requesting |
| Fails to decrypt | UKEK in the radio is from an older load sheet | Compare the key ID in the radio with the load sheet |
| Radio says "reg failed", and the log repeats registration ACCEPT | A DVM build without fixes 2 and 3 below | Help, Check deployment shows the DVM build red |
| Rekeying stopped after a power cut | Nobody signed in | Diagnose shows Keys locked |
| Site will not link | UDP 62031 is blocked, or an old join code | The site's log |
| Everything heard twice on V.24 | The station and DVM both repeat | Channel, DVM repeats what it hears |
| FNE stops when a radio sends IP data | A DVM build without the fix below | `--binaries` was used |

## Four DVM bugs it works around

All are in release 2026-11-28. The patches are in `fixes/`. When one changes, raise `FIXES` in `dvm-job` and `BUILD` in `dvmm/jobs.py`, so the page offers a rebuild.

1. **The FNE stops when it answers a radio's IP data.** `Assembler::assemble()` asserts that user data is not null, but an acknowledgment has none. Release builds keep the assert. `fixes/1-fne-ip-data-crash.patch` removes that one line. The code after it already handles null.
2. **dvmhost sends no data on a simplex board.** `Data::writeRF_PDU()` queues the packet only when `system.duplex` is true, but the log says "transmitting network PDU" either way. Every registration answer, acknowledgment and key message is lost, so no rekey can work. Voice is not affected. `fixes/2-simplex-data-transmit.patch` always queues it, and keeps local repeat for duplex only. `tests/test_hat.py` proves it with a pretend board.
3. **The FNE never acknowledges a conventional data registration.** The request is a confirmed packet, so the radio waits for a link-layer ACK, resends the same packet (an APX tries 4 times, 3.3 s apart, by default), then says "reg failed". DVM sends that ACK for trunked registration but not here. `fixes/3-registration-ack.patch` adds it.
4. **dvmhost stops when asked for DMR affiliations while DMR is off.** DVM Manager refuses the request instead.

## Seen working on real hardware

- Raspberry Pi 4 with Debian 13: the installer, the build and a simplex MMDVM hat.
- An APX on a conventional channel: heard by the hat, and it registers for data with the FNE. The FNE gives it an IP address.

## Not proven yet

- A finished rekey on a real radio.
- Flashing a real hat from the page, and guided calibration with a real radio. Both pass against pretend hardware (`tests/test_flash.py`, `tests/test_hat.py`).
- V.24 stations, and rekeying through one.
- An APX rekeying on a conventional channel with DVM's KMF. The code supports it. No report of it was found.

If a person gets one of these working, ask them to write it down here.

## The code

| File | Job |
|---|---|
| `dvm_manager.py` | Web server, sessions, access tokens, request routing |
| `dvmm/app.py` | Setup, channel, keys, radios, talkgroups, files, backup |
| `dvmm/more.py` | Installs, linked machines, bridge, patch, calibration, feeds, deployment check |
| `dvmm/hub.py` | The suite, and the line a joined machine keeps open to it |
| `dvmm/control.py` | Every DVM command, as a table |
| `dvmm/cal.py` | DVM's calibration mode, and the sweep that finds the receive offset |
| `hat_flash.py` | Saves, writes and checks hat firmware. Runs as root from `dvm-job`. |
| `firmware/` | Hat firmware built from dvmfirmware-hs by `tools/firmware.sh`. `firmware.json` holds the commit and checksums. |
| `dvmm/events.py` | Reads DVM logs and follows each rekey |
| `dvmm/diag.py` | The Diagnose checks |
| `dvmm/feeds.py` | MQTT and syslog |
| `dvmm/ekc.py`, `dvmm/vault.py` | The encrypted key file, and its sealed password |
| `dvm-job` | The only code that runs as root after install |
| `static/index.html` | The whole page |

Before you change it: never write a key, a UKEK or the key file password to disk in the clear, and never widen what an access token or the sudo rule can do without saying so. Run all four tests in `tests/`. If a feature changes, change its guide in the same commit.

## Adopting a new DVM release

`.github/workflows/dvm-release.yml` opens an issue for each new release. Work through it in this order.

1. Read **What changed**. Add a control for each new command, and check the rekey log patterns in `dvmm/events.py`.
2. Update the guides for anything that changed.
3. Put the new commit in `dvm-job` and in `dvmm/jobs.py`, with its release date.
4. Copy the new example files into `templates/`.
5. Run `tools/upstream.py baseline` on the new source, so the next comparison starts from here.
6. Run all the tests. Machines then offer the update under System.

## DVM's support policy

DVM's settings files ask AI tools to tell people this: DVMProject support does not troubleshoot or validate settings that an AI tool wrote or changed. DVM Manager was written with AI help, and it writes those files. Tell people that before you send them to the DVM community.
