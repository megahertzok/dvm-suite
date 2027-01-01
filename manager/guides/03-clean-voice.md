# Get clean voice first

Do this before anything with keys. Key messages fail on a signal that still sounds fine.

## Check the board

1. Open **Channel** and press **Identify the board**.
2. It must say DVM firmware.

| Answer | Do this |
|---|---|
| DVM firmware | Go on. |
| DVM firmware, old build | Flash it. |
| Stock MMDVM firmware | DVM cannot use it. Flash it. |
| No answer | Power off and reseat the board. Check that you rebooted after setup. |

Flashing is done by hand, because the command depends on the board. Follow [dvmfirmware-hs](https://github.com/DVMProject/dvmfirmware-hs).

## Tune it

1. Program the radio with the same frequency and NAC, talkgroup 1, lowest power.
2. Stand several feet away. Too close can overload the board.
3. Key up for five seconds. **Radio heard** turns green on **Diagnose**.
4. On **Channel**, read the error rate. Move the receive offset 100 Hz, save, and key up again.
5. Keep the setting with the fewest errors.
6. Set the transmit offset to the same number. They usually track each other.

## Prove both directions

1. Open **Network** and press **Add a talkgroup**.
2. Use number 2, and tick **Parrot**.
3. Select talkgroup 2 on the radio and talk. You should hear yourself come back.

**It worked if** errors stay under 1% and the parrot sounds clean.

## Calibrate, if you need more

**Channel**, then **Calibrate**, runs DVM's own calibration mode. dvmhost stops while it runs.

1. Press **Start**.
2. Press **P25 error rate**, then key up a radio. The error rate scrolls by.
3. Adjust, and watch it drop.
4. Press **Save changes**, then **Finish**.

The test tones need a service monitor. **Transmit** really keys the board. It lets go after 3 minutes, or 15 seconds after you close the page.
