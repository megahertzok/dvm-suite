# When something is wrong

Start with **Overview**. It checks every link in order. Fix the first red one, and the ones after it often clear.

| Circle | It means | If it is red |
|---|---|---|
| Board | The serial port is there | Reseat the board. Check the port on **Channel**. Free the Pi's port under **System**, if it offers that. |
| dvmhost | The program runs | Start it. If it stops again, read the last lines of the log. |
| Firmware | The board answers | **Channel**, then **Identify the board**. |
| Link | The site logged in to the FNE | Check the address, and that UDP 62031 is open. |
| Radio heard | A radio came through | Check frequency, NAC and tuning. |
| FNE | The core runs | Start it, then read the log. |
| Sites | A site is logged in | Look at the site's Link circle. |
| Data | A radio sent data | Turn on packet data for the channel in CPS. |
| Keys | The keys are open and complete | Sign out and in. Add a voice key. |
| Cleared | A radio may rekey | **Radios** says what each one is missing. |
| Rekey | The last attempt | Open **Rekeying**. |

## Read the log

- **Log** shows every program together. Filter by rekeying, radio, or warnings.
- For more detail, open **Controls**, then **Detailed logging**, and turn on **P25 detail**. Turn it off after.
- To keep logs somewhere else, use **Integrations**, then **Syslog**.

## Messages nobody could name

DVM knows a lot of P25, but not all of it. **Log**, then **Not identified**, collects what it could not name.

1. Turn on **P25 detail** and **P25 raw signaling** under **Controls**.
2. Do the thing you want to catch.
3. Open **Not identified** and press **Copy all**.

The same list is saved as `unidentified.txt` with the logs, so you can go back to it later.

## Undo a change

**System**, then **Edit files by hand**. Pick a file, load an older version, and save. The last 15 are kept.

## Start the web page again

On the machine: `sudo systemctl restart dvm-manager`. Then sign in, so the keys unlock.
