# DVM Manager

Web interface for `dvmhost`, `dvmfne` and its KMF. It runs on the Pi or server itself, and it is built for troubleshooting first. No trunking needed.

Tested against the real `dvmfne` and `dvmhost` (commit a5ccc51) with a simulated modem. **Not yet tested with a real board or radio.**

## Install on a Pi with a hotspot hat

Use a Pi 4 or newer with 64-bit Raspberry Pi OS.

```bash
git clone -b dvm-manager https://github.com/megahertzok/dvm-suite
cd dvm-suite/manager
sudo ./install.sh --uart
sudo reboot
```

The repo is private, so git asks for a GitHub sign-in. Use a read-only access token as the password, not your GitHub password. Drop `-b dvm-manager` once this is merged.

Building DVM is the slow part. At the end it prints an address and a setup code. Open the address, accept the certificate warning, and pick a password.

On a server with no radio, use `sudo ./install.sh --local-only`. Open UDP 62031 to your sites. Reach the web page through an SSH tunnel.

## First rekey on the bench

1. Setup: choose **Everything**, then enter a frequency you are licensed for.
2. **Channel**, then **Identify the board**. It must say DVM firmware. See below if it does not.
3. **Diagnose**: key up a radio. Adjust the receive offset until errors stay under 1%.
4. **Keys**: add a throwaway voice key.
5. **Radios**, then **Add a radio**. Load the UKEK it shows with KFDtool, and set both RSIs.
6. In the codeplug: same KMF ID, packet data on for the channel, OTAR on.
7. Request a rekey from the radio and watch **Rekeying**.

Use a spare radio. A rekey changes the keys inside it.

## Which firmware is on my board?

**Identify the board** asks it in both languages:

| Answer | Meaning |
|---|---|
| DVM firmware | Good. Protocol 3 or higher is current enough. |
| Stock MMDVM firmware | Works, but DVM cannot use it. Flash it. |
| No answer | Not seated, serial port not freed, or blank. |

Flashing is done by hand for now, because the command depends on the board and the Pi. Follow [dvmfirmware-hs](https://github.com/DVMProject/dvmfirmware-hs). Match the build to the board name printed on it, for example `mmdvm-hs-hat` or `mmdvm-hs-hat-dual`. One warning: the upstream command for newer Raspberry Pi OS ends in `-520`, which looks like a typo for `-532`. Check before you use it.

## How keys are protected

- Keys live in `/etc/dvm/key_container.ekc`, an encrypted KFDtool container.
- DVM wants that file's password in its config in the clear. Here the config on the card only has a placeholder.
- The real password is sealed with AES-256-GCM under your sign-in password (`vault.json`).
- After you sign in, the working config is written to `/run/dvm`, which is memory. Power off and it is gone.
- Until you sign in after a power cut, voice works and rekeying does not.
- **There is no password reset.** Lose it and the keys are gone. Keep an export.

Someone with root on a running, unlocked machine can still read the keys. If you use swap, encrypt it or turn it off.

## Moving the FNE to a server later

1. **System**, then **Download backup**.
2. Install on the server and restore the FNE from that file.
3. On the server: **Network**, then **Connect another site**, to get a join code.
4. On the Pi: **Network**, then **Move the FNE to a server**, and paste it.

## Known gaps

- The KMF cannot push a rekey. Stock DVM waits for the radio to ask.
- No calibration tones or firmware flashing from the page yet. `dvmhost --cal` still does the tones.
- One sign-in, no separate users. No alerts.

## Tests

```bash
python3 tests/test_tracker.py
python3 tests/test_board.py
python3 tests/test_live.py /folder/with/dvmfne-and-dvmhost
```
