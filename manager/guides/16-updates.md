# Updates

**Updates** shows the three things that can be updated, in the order to do them.

| Item | Where it comes from | What stops meanwhile |
|---|---|---|
| DVM Manager | The `dvm-suite` folder on this machine, by `git pull` | The page, for a few seconds |
| DVM programs | DVMProject's source, built here with our fixes | Nothing, until they restart at the end |
| Hat firmware | DVMProject's dvmfirmware-hs, already built and included | The radio side, for about two minutes |

Press **Check now** to look for a newer DVM Manager. Nothing installs by itself.

## DVM Manager

1. Press **Update**.
2. The page drops out near the end. Reload it and sign in. Signing in also unlocks the keys.

Git runs as the person who owns the folder and uses their GitHub sign-in. If GitHub refuses, run `git pull` in that folder once by hand.

## DVM programs

**Build and restart** appears when this version of DVM Manager comes with a newer DVM or new fixes. It takes about as long as the first build did. Each program that was running restarts at the end.

A new DVM release shows up here only after it passes DVM Manager's tests.

## Hat firmware

1. Press **Check the board**. It reads the version that is on the hat.
2. Press **Flash**, and say whether the hat has one antenna connector or two.
3. Keep the Pi powered until it finishes.

In order, it:

1. Pauses dvmhost.
2. Starts the chip's own loader, using pins 20 and 21 of the Pi.
3. Checks that it is the right chip.
4. Saves the firmware that is on it now.
5. Writes the new firmware and reads it back to check.
6. Asks the board for its version, and starts dvmhost.

If it stops before step 5, nothing on the hat has changed. If it stops during step 5, press **Flash** again. The loader is permanent, so an interrupted flash does not ruin the hat.

Recalibrate after a firmware update. See *Calibrate the board*.

### Put the old one back

Every flash saves a copy first. They are listed under **Saved hat firmware**, and **Put it back** restores one.

### If the loader does not answer

Some hats do not connect pins 20 and 21. Bridge the two pads marked BOOT or J1 while you press **Flash**, and remove the bridge afterward.

### Which boards

MMDVM_HS_Hat and MMDVM_HS_Dual_Hat boards with a 14.7456 MHz oscillator, on a Raspberry Pi's pins. Others need their own steps, in [dvmfirmware-hs](https://github.com/DVMProject/dvmfirmware-hs).

## By hand

```
cd dvm-suite && git pull && cd manager && sudo ./install.sh
cat /var/log/dvm-job/manager.log
cat /var/log/dvm-job/firmware.log
ls /var/lib/dvm-firmware
```
