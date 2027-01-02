# Run several machines from one page

DVM Center is a DVM Manager that also manages the others. It works like vCenter with ESXi hosts. Each machine still works by itself if DVM Center is off.

## Make a DVM Center

1. Pick a machine that is always on, with a steady address. It can run other applications too, or nothing else.
2. Open **Applications**, then **Turn on** next to DVM Center. Or use **System**.
3. **All machines** appears at the top of the menu, and becomes the first page you see.

## Add a machine, before anything is installed on it

1. Open **All machines** and press **Add a machine**.
2. Check the address. It must be one the new machine can reach.
3. Copy the command it makes, and run it on the new machine.
4. The machine shows up on the page. Press **Set up**.
5. Choose its password, then pick its applications and watch them install. All of it happens from DVM Center.

If the machine already has DVM Manager: **System**, then **Join a DVM Center**, and paste the code.

## Where machines can be

Machines call out to DVM Center, so they work behind a home router. Only DVM Center's own port, TCP 8443, has to be reachable.

## Signing in to each machine

Every machine keeps its own password, and DVM Center never stores one. On the machine's **System** page you choose what DVM Center needs:

| Setting | What happens |
|---|---|
| Ask for the password | DVM Center asks each time. The safest. |
| Let it in without a password | Anyone signed in to DVM Center can open this machine. Showing, loading or exporting a key, and anything else that asks for a password, still asks for this machine's own. |

To manage a machine from DVM Center's public address, it has to let DVM Center in. See *Remote access and passkeys*.

## How it is locked down

- A code works once and lasts one hour.
- The code carries DVM Center's fingerprint. The new machine refuses to talk to anything else.
- DVM Manager does not get free run of a machine. It may start and stop the DVM programs, and run a short list of fixed jobs.

## Move DVM-FNE to a server later

1. On the old machine: **System**, then **Download backup**.
2. On the server: add DVM-FNE, then **System**, **Restore** from that file.
3. On the server: **Talkgroups and sites**, then **Connect another site**, to make a join code.
4. On the old machine: **Talkgroups and sites**, then **Move the FNE to a server**, and paste it.

A join code connects a site to a DVM-FNE. A Center code connects a machine to DVM Center. They are different.

## Remove a machine

**All machines**, then **Remove**. The machine keeps running. DVM Center just forgets it.
