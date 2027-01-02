# Updates

**Updates** shows three separate things, in the order to do them. Each one says **Up to date** or **Update needed**. Updating the first does not update the second.

| Item | Where it comes from | What stops meanwhile |
|---|---|---|
| DVM Manager | The `dvm-suite` folder on this machine, by `git pull` | The page, for a few seconds |
| DVM programs: DVM-FNE, DVM-Host, DVM-Bridge and DVM-Patch | Ready-made from GitHub: DVMProject's source with our fixes | Radios drop for a few seconds at the end, when the changed programs restart |
| Hat firmware | DVMProject's dvmfirmware-hs, already built and included | The radio side, for about two minutes |

Press **Check now** to look for a newer DVM Manager. Nothing installs by itself.

Below the list is what is new, and whether you need it. **What earlier updates brought** holds the rest.

## Progress and logs

- A running update shows at the top of every page, with the step it is on. You can leave the page or close the browser.
- **View log** on each row opens the log of its last run, with the result and the time. **Copy log** copies all of it.
- If an update fails, every page says so for a day, with a button to its log.

## DVM Manager

1. Press **Update**.
2. The page drops out near the end. Reload it and sign in. Signing in also unlocks the keys.

Git runs as the person who owns the folder and uses their GitHub sign-in. If GitHub refuses, run `git pull` in that folder once by hand.

## DVM programs

**Update and restart** appears when this version of DVM Manager comes with a newer DVM or new fixes. Until you press it, the old programs keep running, and every page says so.

1. It downloads the programs for this kind of machine, 64-bit ARM or 64-bit PC.
2. It checks the file's SHA-256 against the one that came with DVM Manager. If they differ, the file is thrown away.
3. It installs the programs that changed, and restarts only those.

If GitHub has none for this machine, cannot be reached, or the check fails, it builds them here instead. That is slow on a Pi. **Build on this machine** does the same on purpose.

GitHub builds them in the open: `.github/workflows/programs.yml`. Each download holds DVM's license, the patches and the exact commit.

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

On an MMDVM_HS_Dual_Hat rev 1.3, bridge the two **JP1** pads with solder. That ties the chip's BOOT1 pin to ground. The Pi controls BOOT0 itself. If the 2x3 BOOT header is fitted, you can leave JP1 open and put a jumper on BOOT1 to ground (0) instead. Leave BOOT0 without a jumper.

On the original design JP1 can stay bridged if the hat is only used on a Pi. One clone maker says to open it again after flashing, so do that if the hat does not start.

Other hats may mark the pads J1. Power the Pi off before you solder.

### Dual hats on one frequency

In bench mode a dual hat uses only its first radio, the one that transmits in duplex. Put the antenna on the jack marked **TX**. The RX jack is not used.

### Which boards

MMDVM_HS_Hat and MMDVM_HS_Dual_Hat boards with a 14.7456 MHz oscillator, on a Raspberry Pi's pins. Others need their own steps, in [dvmfirmware-hs](https://github.com/DVMProject/dvmfirmware-hs).

## By hand

```
cd dvm-suite && git pull && cd manager && sudo ./install.sh
cat /var/log/dvm-job/manager.log
cat /var/log/dvm-job/install.log
cat /var/log/dvm-job/firmware.log
cat /opt/dvm/bin/commit          # the DVM commit, then our build number
ls /var/lib/dvm-firmware
```
