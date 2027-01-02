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

**Updates** flashes it for you. See *Updates*.

## Tune it

1. Program the radio with the same frequency and NAC, talkgroup 1, lowest power.
2. Stand about 6 feet away. Too close can overload the board.
3. Key up for five seconds. **Radio heard** turns blue on **Overview**.
4. Open **Channel**, then **Calibrate**, and follow the steps. It finds the best setting by itself. *Calibrate the board* has the details.

## Prove both directions

1. Open **Talkgroups and sites** and press **Add a talkgroup**.
2. Use number 2, and tick **Parrot**.
3. Select talkgroup 2 on the radio and talk. You should hear yourself come back.

**It worked if** errors stay under 1% and the parrot sounds clean.
