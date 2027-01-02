# Rekey over IP

A radio can reach the KMF in two ways. DVM supports both, and DVM Manager can run both at once.

| Way | How it finds the KMF | Setup here |
|---|---|---|
| By radio ID | Straight over the radio channel's data link | Always on |
| Over IP | An IP address and port in the codeplug | One switch |

If your OTAR profile in CPS has a **KMF IP Address**, your radio may use IP. Turn it on if the log shows data from the radio but no rekey request.

## Turn it on

1. Open **Key settings** and tick **Rekey over IP too**. Press **Save and restart**.
2. Every radio on the list gets an IP address. See it under **Radios**, then **Manage**.
3. In CPS, open the **ASTRO OTAR Profile** and set:
   - **KMF IP Address**: `10.25.25.1`
   - **KMF UDP Port**: `64414`
   - **Subscriber OTAR Port**: leave it alone at first
4. Choose how the radio gets its IP address. Either works:
   - **From the FNE**: Conventional System, **Features**, **CAI Data Registration** on. In the Data Profile, **Subscriber Air-Interface IP Address** `0.0.0.0`.
   - **Fixed**: CAI Data Registration off, and that IP address set to the one under **Radios**.
5. Ask for a rekey, as in *Your first over-the-air rekey*.

These addresses are private to DVM. They do not touch your home network.

## What you should see

The radio registers with the KMF first, then asks. Both show on **Rekeying** or in the log.

| You see | Do this |
|---|---|
| The radio says **reg failed** | It asked for an IP address and heard no answer. Check **Updates** for a newer DVM build, then check that the radio hears the board with the parrot. |
| COS light, then PTT light on the hat, but the radio shows no signal | The hat answers and the radio does not hear it. Check the antenna (**TX** jack on a dual hat), then raise **RF power** on **Channel**. |
| Used an IP address it was not given | Make the radio's address match the one under **Radios**. |
| Asked over IP before registering | Check the KMF address and port in the codeplug. |
| Did not ask for an answer | Check the OTAR profile. DVM stays quiet when a request says no reply is wanted. |

## Keep it private

The KMF listens on UDP 64414. Do not forward that port from the internet. Radios reach it over the air.

## Good to know

DVM's 2026-11-28 release has four bugs that break rekeying. One stops the FNE when a radio sends it IP data. One keeps a simplex board from sending any data. In the third, the FNE never acknowledges the radio's registration. In the fourth, a first rekey sends voice keys wrapped with the wrong key, and the radio answers "failed to decrypt". DVM Manager fixes all four when it builds DVM. A build you bring with `--binaries` needs the same fixes, from `manager/fixes`.
