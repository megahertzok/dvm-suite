# For AI assistants helping with a DVM Manager deployment

Someone sent you this file because they are installing, using or fixing DVM Manager. It holds what you need to help correctly. People may read it too.

## How to help

1. **Ask for the deployment check first.** In the app: Help, then Check this deployment, then Copy. It grades the setup against the guides and holds no keys or passwords.
2. **Find the first failure.** Checks run in order, and later ones depend on earlier ones. Do not chase the third problem while the first is open.
3. **Compare what they did with the guide.** If a step was skipped or done differently, say so plainly. Name the guide and the step, and ask them to redo it. Do not guess a workaround for a skipped step.
4. **Verify, do not assume.** Every step below has a check. Ask for its result before you move on.
5. **Say when you do not know.** The section *Not proven yet* lists what nobody has tested. Do not present those as working.
6. **Keep secrets out of the chat.** Never ask for `/etc/dvm`, a key, a password, a join code, a Center code or a load sheet. If one is pasted, tell them to replace it.
7. Be direct and respectful. Skipping a step is common, and the fix is usually quick.

## What it is

| Item | Value |
|---|---|
| Purpose | Web manager for DVMProject (`dvmhost`, `dvmfne`, `dvmbridge`, `dvmpatch`) |
| Language | Python 3 standard library, plus `python3-cryptography`. One HTML page, no build step. |
| DVM version | Pinned to commit `a5ccc5131cc544fb6c427e288cadc7b0f2c72c4c` (2026-11-28), with the fixes below. |
| Target | 64-bit Raspberry Pi OS, Debian or Ubuntu, with systemd |
| Web page | HTTPS on TCP 8443, self-signed certificate |
| Runs as | User `dvm`, not root |

## Order of a correct install

| Step | Do | Verify |
|---|---|---|
| 1 | `sudo ./install.sh` from the `manager` folder | `systemctl is-active dvm-manager` prints `active` |
| 2 | Open `https://MACHINE:8443`, enter the setup code, set a password | The list of applications appears |
| 3 | Install DVM-FNE, DVM-Host, or both. It downloads them. | `/var/log/dvm-job/install.log` ends in `JOB OK` |
| 4 | Answer its questions: name, frequency, NAC, serial port, license | Overview shows circles |
| 5 | Reboot, if it used a hat on a Pi | `/proc/cmdline` has no `console=serial0` or `console=ttyAMA0` |
| 6 | Sign in again | Overview: Keys is not locked |
| 7 | Identify the board. Flash it from **Updates** if it is old | It says DVM firmware, and **Updates** shows the hat up to date |
| 8 | Channel, Calibrate | Error rate under 1% |
| 9 | Add DVM-EKC, then a voice key, then a radio, then load its UKEK by keyloader | Radios says Ready to rekey |
| 10 | Request a rekey from the radio | Rekeying shows each step, ending in the new keys |

The guides in `guides/` cover each step in full.

## The applications

| Name on the page | DVM program | Turned on by | Its pages |
|---|---|---|---|
| DVM-FNE | `dvmfne` | `role` is `fne` or `both` in `manager.json` | Talkgroups and sites, Radios |
| DVM-Host | `dvmhost` | `role` is `host` or `both` | Channel, Calibrate |
| DVM-EKC | The KMF inside `dvmfne` | `master.kmf.enable` and `master.crypto_container.enable` in `fne-config.yml` | Keys, Rekeying, Key settings |
| DVM-Bridge | `dvmbridge` | `bridge-config.yml` | Audio and patches |
| DVM-Patch | `dvmpatch` | `patch-config.yml` | Audio and patches |
| DVM Center | none | `hub` in `manager.json` | All machines |

`App.app_add` and `App.app_remove` in `dvmm/app.py` do the work. A removed application keeps its settings.

To add another one: put it in `PROGRAMS` in `dvmm/jobs.py` and in `dvm-job`, give it a service in `install.sh`, teach `app_add` its settings, and add it to `PROG` and `NAV` in `static/index.html`. Inside the code and in join codes, DVM Center is still called `suite` or `hub`, so that older machines keep working with newer ones.

## Files on a machine

| Path | What it is |
|---|---|
| `/opt/dvm/manager` | This program, owned by root |
| `/opt/dvm/bin` | DVM programs, and `commit` |
| `/etc/dvm` | Settings, owned by `dvm`, mode 700 |
| `/etc/dvm/config.yml` | dvmhost settings |
| `/etc/dvm/fne-config.yml` | FNE settings. The key file password in it reads `SEALED-BY-DVM-MANAGER`. That is correct. |
| `/etc/dvm/key_container.ekc` | Keys, encrypted |
| `/etc/dvm/kmf-message-numbers.dat` | The KMF's next outbound message number per radio, `rsi number` per line, written by the FNE (fix 9). Not secret. Deleting it only costs the next rekey if the radio has seen a higher number. |
| `/etc/dvm/vault.json` | The key file password, sealed under the sign-in password |
| `/run/dvm/fne-config.yml` | The working copy in memory. `dvmfne` reads this one. |
| `/etc/dvm/history` | Last 15 versions of each file |
| `/var/log/dvm` | DVM logs, and `unidentified.txt` |
| `/etc/dvm/manager.json` | DVM Manager's own settings: role, groups, the list of bridges, patches and console channels, the rekey queue |
| `/etc/dvm/bridge-<id>.yml`, `patch-<id>.yml` | One settings file per bridge, patch or console channel. Older installs keep `bridge-config.yml` and `patch-config.yml` for the one they had. |
| `/etc/dvm/passkeys.json` | Public halves of passkeys |
| `/etc/dvm-tunnel/token` | The Cloudflare tunnel token, root only |
| `/var/log/dvm-job` | Install, update, firmware and serial port logs |
| `/var/lib/dvm-firmware` | Hat firmware saved before each flash |
| `/opt/dvm/source` | The folder DVM Manager was installed from, which is where updates come from |

## Ports

| Port | For | Open to |
|---|---|---|
| TCP 8445 | The public listener for the Cloudflare tunnel | This machine only |
| TCP 8443 | Web page and DVM Center | People who manage it, and joined machines |
| UDP 62031 | Sites logging in to the FNE | Your sites |
| UDP 64414 | KMF over IP | Nobody outside. Radios reach it over the air. |
| TCP 9990, 9991 | DVM's own control ports | This machine only |
| UDP 35001 and up | Console channels' audio between their bridges and DVM Manager | This machine only |
| UDP 32001, 34001 | A bridge's audio by default; each one you add picks its own | Whatever you send audio from |

## Rules that must hold

If one is broken, fix it before anything else.

- The radio's **RSI equals its radio ID**. DVM drops a rekey message when they differ.
- The **KMF ID** is the same in the radio, the keyloader and DVM Manager. The default is 9999999.
- Each radio has **its own UKEK**, in CKR 61440 or higher. Voice keys go in 61439 or lower.
- Write every key ID, CKR, NAC and KMF ID in **both decimal and hex**, as `1001 dec (3E9 hex)`. Tools differ on which they want. DVM logs write hex as `$03E9`.
- Write radio IDs in **decimal only**, and say so: `48207 dec`. Every tool uses decimal for them.
- The KMF sends **AES-256 keys only**.
- A radio must be listed, enabled and allowed to rekey.
- **The radio starts the rekey**, or the KMF does with build 8 and the radio only takes it right after it has sent data or finished a call.
- Rekeying needs someone to have signed in since the last power-up. Voice does not.
- For IP, the radio's address must match the one under Radios. The FNE refuses it otherwise.
- Only one program may use the board's serial port at a time.

## Mistakes to look for

| Symptom | Usual cause | Confirm by |
|---|---|---|
| Board red on a Pi hat | Skipped the reboot, or the board is not seated | `ls -l /dev/ttyAMA0` and `/proc/cmdline` |
| Firmware red | Stock MMDVM firmware | Channel, Identify the board |
| Radio not heard | Wrong NAC or frequency, or tuning is off | Compare the codeplug with Channel |
| Key messages fail, voice is fine | Blocks lost on the air, and a DVM build without fix 5 below | `exceeded retries` in the log, and `/opt/dvm/bin/commit` ends in less than `-5` |
| The page was updated but a fix is not there | The DVM programs are separate and were not updated | **Updates**, row 2 |
| Password lost | | `sudo dvm-manager reset-password`, before any reboot |
| Ready to rekey, but nothing arrives | Data is off for the channel, or the radio is using IP | The log, while requesting |
| The radio has its keys, but never acts finished | A DVM build without fix 6 below | `unable to encrypt outer KMM` in the FNE log, right after CHANGEOVER_CMD |
| Temporary key rejected | UKEK in the radio is from an older load sheet | Compare the key ID in the radio with the load sheet |
| Temporary key accepted, then the voice key answers `status = $06 (FAILED_TO_DECRYPT)` | A DVM build without fix 4 below | `/opt/dvm/bin/commit` ends in less than `-4` |
| `Error opening EKC: expected <`, then `no UKEK found` | A key file saved by a DVM Manager older than 2027-01-01 | Update, then change any key to save it again |
| Radio check, call alert or inhibit does nothing | The site runs DVM programs older than build 7 | `/opt/dvm/bin/commit` on the site ends in less than `-7`; Recent commands on the Radios page shows Sent but no Answered |
| Rekey now does nothing | The FNE runs DVM programs older than build 8, or the radio is idle | `KMF-initiated rekey` missing from the FNE log; or queue it with Rekey when heard |
| The console hears nothing | Its bridge is stopped, or the page is not at an https address | Dispatch shows bridge stopped; the browser refuses the microphone on http |
| Radio says "reg failed", and the log repeats registration ACCEPT | A DVM build without fixes 2 and 3 below | Help, Check deployment shows the DVM build red |
| Rekeying stopped after a power cut | Nobody signed in | Overview shows Keys locked |
| Site will not link | UDP 62031 is blocked, or an old join code | The site's log |
| Everything heard twice on V.24 | The station and DVM both repeat | Channel, DVM repeats what it hears |
| FNE stops when a radio sends IP data | A DVM build without the fix below | `--binaries` was used |

## Fifteen DVM bugs and gaps it works around

All are in release 2026-11-28. The patches are in `fixes/`. When one changes, follow *Shipping a new build* below.

1. **The FNE stops when it answers a radio's IP data.** `Assembler::assemble()` asserts that user data is not null, but an acknowledgment has none. Release builds keep the assert. `fixes/1-fne-ip-data-crash.patch` removes that one line. The code after it already handles null.
2. **dvmhost sends no data on a simplex board.** `Data::writeRF_PDU()` queues the packet only when `system.duplex` is true, but the log says "transmitting network PDU" either way. Every registration answer, acknowledgment and key message is lost, so no rekey can work. Voice is not affected. `fixes/2-simplex-data-transmit.patch` always queues it, and keeps local repeat for duplex only. `tests/test_hat.py` proves it with a pretend board.
3. **The FNE never acknowledges a conventional data registration.** The request is a confirmed packet, so the radio waits for a link-layer ACK, resends the same packet (an APX tries 4 times, 3.3 s apart, by default), then says "reg failed". DVM sends that ACK for trunked registration but not here. `fixes/3-registration-ack.patch` adds it.
4. **The rekey after a warm start wraps voice keys with the temporary key.** The temporary key is a TEK. An APX accepts the warm start, then answers the rekey with Failed to Decrypt. `fixes/4-rekey-key-wrap.patch` wraps them with the UKEK, and keeps the temporary key for the outer encryption and the MAC. It also accepts the radio's answer under the temporary key. DVM's own unit test expects the old behavior (`rekey->getKId() == temporaryKId`). `tests/test_hat.py` runs the whole exchange.
5. **Lost blocks end a rekey.** A key message is 7 blocks. When a radio misses some, it answers with a list (response class 2, type 0, and a block of 64 flags: the low bit of the first octet is block 0, and a clear bit is missing). DVM ignores the list, sends the whole packet twice and gives up. At 0.5% bit errors a 7-block packet is lost about 4 times in 5, so that rarely works. The other way, DVM asks for a resend as class 2, type 1 with no list, and an APX waits about 9 seconds before it answers that. The KMF meanwhile gives up after 10 seconds. `fixes/5-resend-lost-blocks.patch` sends just the missing blocks (full message flag clear) up to 4 times, falls back to the whole packet if the radio names the same blocks three times running, asks for its own missing blocks with the standard list and merges them, and raises the KMF wait to 30 seconds. `tests/test_hat.py` covers all of it. Whether an APX keeps its good blocks between resends has not been seen on a real radio yet.
6. **The changeover never goes on the air.** An APX acknowledges the rekey under the temporary key. The FNE erases that key as soon as the acknowledgment is good, then tries to encrypt the Changeover with it: `unable to encrypt outer KMM, KEK not found`. The log still shows CHANGEOVER_CMD. The radio has its keys and works, but is never told the rekey is over. As released, DVM refuses that acknowledgment, so this only shows with fix 4. `fixes/6-changeover-key.patch` encrypts it with the voice key that signs it. `tests/test_hat.py` reads it off the air.
7. **Radio commands never reach the air on a conventional channel.** `ControlSignaling.cpp` in dvmhost gates TSDUs in two places, RF and network, and both only let through what a trunking control channel uses. Radio check, call alert, inhibit, uninhibit, status and messages are accepted by the REST API, logged, and dropped. `fixes/7-conventional-radio-commands.patch` lets IOSP_EXT_FNCT, ISP_STS_Q_RSP, IOSP_STS_UPDT and IOSP_MSG_UPDT through on RF, and FNE-originated EXT_FNCT, CALL_ALRT, RAD_MON, STS_Q, STS_UPDT and MSG_UPDT through from the network, on a conventional channel. The radio's answers are TSDUs on the air; dvmhost's activity log has them but its main log only with verbose on, as `(RF) P25, TSDU ..., IOSP_EXT_FNCT ... op = $80, arg = ..., tgt = <rid>`, which `dvmm/events.py` reads. `tests/test_hat.py` sends each one and reads it off the air.
8. **The KMF never starts a rekey.** DVM only answers a radio's request. `fixes/8-kmf-starts-rekey.patch` adds `PUT /p25/kmf/rekey {dstId, peerId}` to the FNE REST API, which sends a clear Warm-Start to the radio through that peer, and logs `KMF-initiated rekey, RSI = <rid>, peer = <peer>`. The rest of the exchange is DVM's own. DVM Manager uses it for **Rekey now** and for **Rekey when heard** (`dvmm/fleet.py`): Motorola's Secure Communications guide says a conventional radio takes a rekey only right after it sends data or ends an inbound call, once per 10 minutes, so the page queues one and fires it on the next call end, data packet or command answer from that radio, and queues one by itself when a radio logs Unable to Decrypt.
9. **dvmhost stops when asked for DMR affiliations while DMR is off.** DVM Manager refuses the request instead.
10. **The FNE can stop writing the time on log lines**, after a race while it copies a site's log. `dvmm/events.py` reads lines without one.
11. **The KMF's message numbers start over at every restart.** `P25OTARService::reserveOutboundMessageNumbers()` keeps the per-RSI outbound MN in memory, starting at 3. A radio remembers the highest MN it saw under each key and drops a lower one as a replay, silently: after an FNE restart a direct Rekey Command under a key the radio already holds gets no Rekey Ack at all, and the KMF times out. A warm start still works only because its temporary key is new. `fixes/9-kmf-ends-the-update.patch` writes the numbers to `kmf-message-numbers.dat` beside the key file on every reserve, reads them at first use, and starts a radio it has never numbered at `4096 + (minutes since the epoch & 0x3FFF)`, above anything a run that kept no record could have used. Seen 2027-01-02 on an APX 8000: FNE restarted 11:04:46, `reserved ... first = 3`, Rekey Command received in full, no answer.
12. **Nothing tells the radio the update is over.** After the Changeover Response (or, with changeover off, after the last Rekey Ack) the KMF goes quiet, and an APX sits on *Please Wait*, waiting on the KMF, until its own timer runs out. The same patch sends a **Null Command** (KMM $00, response kind none, a message number, ENH MAC under the same voice key as the changeover; the factory has no class for it, so it is a bare `KMMFrame` header) from `write_KMM_Null_Command()`, logged as `NULL_CMD (Null Command), update complete, llId = <rid>, RSI = <rid>, MN = <n>`. Setting `master.kmf.nullAfterUpdate`, default true, on the Key settings page. `tests/test_hat.py` reads it off the air. Whether the real radio clears its screen on it is listed under *Not proven yet*.
13. **A simplex site never sends its emergency alarm acknowledgment.** dvmhost answers `ISP_EMERG_ALRM_REQ` with `IOSP_ACK_RSP` (service $27, to the radio) the moment it is heard, and the log says so, but `ControlSignaling::writeRF_TSDU_SBF()` hands a TSDU to the modem only `if (m_p25->m_duplex)`. On a simplex hat the radio retries every 4 seconds and gives up. `fixes/10-simplex-ack-and-radio-monitor.patch` queues it on a simplex conventional site as well (trunking signaling still needs duplex). Seen 2027-01-02 on an APX 8000, alarms at 11:14:36, :40, :44, :49, all logged as acknowledged. The same fix class as 2 and 7: DVM assumes a repeater.
14. **No radio monitor command, and the TSBK for it is wrong.** Neither REST API had one. The patch adds `radio-monitor` (with `txMult` 1 to 3) to `PUT /p25/rid` on both, the way check and inhibit are done. `IOSP_RAD_MON::encode()` forgot a shift, so source and target were added together; and DVM's decoder reads the request layout (target first) while the command is source first, so a command relayed from the FNE to dvmhost came out swapped on the air. The patch fixes the shift and swaps the two back in dvmhost's network path for an outbound RAD_MON. `tests/air.cpp` prints the monitored radio as `monitor=`.
15. **One try is all a radio gets.** As released, and with fixes 1 to 10, the KMF waits 30 seconds for the answer to a warm start, then sends the Rekey Command once under a temporary key the radio may never have received, waits 30 seconds more, and drops the transaction; dvmhost sends a confirmed packet once and only answers a radio that asks for blocks. An APX NEXT on the bench took 12 seconds to answer a clean warm start, lost 2 of 5 blocks of the next one, asked for them, and never said another word after the partial resend; the 8000 on the same bench is fine. `fixes/11-keep-trying.patch` adds `master.kmf.responseTimeout` (seconds, default 30) and `master.kmf.attempts` (default 3): the warm start is sent again with a new message number and the same temporary key, then the Rekey Command is sent again, before the KMF gives up; an acknowledgment of any send counts (`currentRekeyMN()` maps an earlier send's MN onto the current one). In dvmhost, `protocols.p25.data.leadInMs` (default 250, was a fixed 104) is the simplex preamble before each packet, `resendWait` (default 12 s) sends the whole packet again when the radio has said nothing, `resendAttempts` (default 4) caps it, and `resendWhole` answers a request for missing blocks with the whole packet. A radio that sends a packet of its own clears the wait, because a NEXT answers a key message with the next one and no link-layer acknowledgment. Logged as `no answer from <rid> in <n> s, resending all <b> blocks, attempt = <k>` and `Warm-Start/Rekey acknowledgment timed out; sending it again ..., attempt = k/n`, both on the Rekeying ladder. DVM Manager's own queue (`dvmm/fleet.py keep_trying()`) then tries a failed radio again every `retryMinutes` (default 10) up to `retryMax` (default 48) times, on a timer as well as when the radio is heard. All of it is on the Key settings page under *Keep trying*.

Not worked around, because it would need a new key file format and KMF: two keysets per CKR, a Key Loss Key, and group rekeys. DVM's EKC holds one keyset.

## Seen working on real hardware

- Raspberry Pi 4 with Debian 13: the installer, the build and a simplex MMDVM hat.
- Flashing an MMDVM_HS_Dual_Hat from the page, and guided calibration with an APX 8000.
- An APX 8000 on a conventional simplex channel, by radio ID: it registers, gets its IP address, asks for a rekey, accepts the warm start, takes an AES-256 voice key, and talks with it. Seen 2027-01-01 with build 5.
- The same radio answering the changeover (`CHANGEOVER_RSP`, keyset 1 to 1) with build 6, 2027-01-02 10:58:01. It then sat on *Please Wait* (bug 12).
- Its emergency alarm heard and logged by dvmhost, 2027-01-02. The acknowledgment did not go out (bug 13).

## Not proven yet

- Radio check, call alert, inhibit and a KMF-started rekey on a real APX. Build 7 and 8 are the first that send them; the pretend board answers them all.
- The Null Command clearing an APX's *Please Wait* screen after a rekey, and the emergency alarm acknowledgment being accepted by an APX on a simplex hat. Build 10 is the first that sends either. Radio monitor on a real radio.
- An APX NEXT finishing a rekey at all. Seen 2027-01-02 with build 10: it answers the warm start after 12 seconds, drops blocks the 8000 does not, and goes quiet after a partial resend. Build 11 is the first that keeps trying; whether the longer lead-in or the whole-packet resend is what it needs is not known yet.
- The dispatch console with a real radio. The bench test talks from one console channel to another through the FNE.
- V.24 stations, and rekeying through one.

If a person gets one of these working, ask them to write it down here.

## The code

| File | Job |
|---|---|
| `dvm_manager.py` | Web server, sessions, access tokens, request routing |
| `dvmm/app.py` | Setup, channel, keys, radios, talkgroups, files, backup |
| `dvmm/more.py` | Installs, linked machines, calibration, feeds, deployment check |
| `dvmm/instances.py` | Every bridge, patch and console channel: its settings file, its process, its peer ID, and adopting the single ones of older versions |
| `dvmm/console.py` | The dispatch console: PCM between the console bridges and the browsers, over a small WebSocket server; emergencies (alarm, acknowledge, clear, radio monitor) |
| `dvmm/fleet.py` | Radio commands, rekey when heard, bulk actions, sites, what is trunking-only, settings categories |
| `dvmm/groups.py` | Nested groups of radios, talkgroups and keys, kept in `manager.json` |
| `dvmm/hub.py` | DVM Center, and the line a joined machine keeps open to it |
| `dvmm/control.py` | Every DVM command, as a table |
| `dvmm/cal.py` | DVM's calibration mode, and the sweep that finds the receive offset |
| `hat_flash.py` | Saves, writes and checks hat firmware. Runs as root from `dvm-job`. |
| `firmware/` | Hat firmware built from dvmfirmware-hs by `tools/firmware.sh`. `firmware.json` holds the commit and checksums. |
| `dvmm/events.py` | Reads DVM logs and follows each rekey |
| `dvmm/diag.py` | The checks on Overview |
| `dvmm/passkeys.py` | WebAuthn for the public address |
| `dvmm/feeds.py` | MQTT and syslog |
| `dvmm/ekc.py`, `dvmm/vault.py` | The encrypted key file, and its sealed password |
| `dvm-job` | The only code that runs as root after install, apart from `cli.py` |
| `cli.py` | `sudo dvm-manager reset-password`, `sudo dvm-manager passkey` |
| `changes.json` | What each version brought. The Updates page shows it. |
| `programs.json` | Where the ready-made DVM programs are, and their SHA-256 |
| `static/index.html` | The whole page |

Before you change it: anything that takes the password, or shows or takes a key, goes in `LOCAL_ONLY` in `dvm_manager.py`, so it is refused at the public address. `tests/test_remote.py` checks that. Never write a key, a UKEK or the key file password to disk in the clear, and never widen what an access token or the sudo rule can do without saying so. Run all the tests in `tests/`. If a feature changes, change its guide in the same commit.

## Shipping a new build

1. Raise `FIXES` in `dvm-job` and in `dvmm/jobs.py`. They must match.
2. Add an entry at the top of `programs` in `changes.json` with the same number. Say who needs it. For a change to the page alone, add one under `manager` instead.
3. Push to the branch `next`, not to `dvm-manager`. `.github/workflows/programs.yml` builds the programs on a release named `programs-COMMIT-FIXES` and prints a new `programs.json`.
4. Put that in `programs.json`, then push both commits to `dvm-manager`. Machines follow that branch, and would build the programs themselves if it came first.

## Adopting a new DVM release

`.github/workflows/dvm-release.yml` opens an issue for each new release. Work through it in this order.

1. Read **What changed**. Add a control for each new command, and check the rekey log patterns in `dvmm/events.py`.
2. Update the guides for anything that changed.
3. Put the new commit in `dvm-job` and in `dvmm/jobs.py`, with its release date. Then follow *Shipping a new build*.
4. Copy the new example files into `templates/`.
5. Run `tools/upstream.py baseline` on the new source, so the next comparison starts from here.
6. Run all the tests. Machines then offer the update under System.

## DVM's support policy

DVM's settings files ask AI tools to tell people this: DVMProject support does not troubleshoot or validate settings that an AI tool wrote or changed. DVM Manager was written with AI help, and it writes those files. Tell people that before you send them to the DVM community.
