# Run several machines from one page

The suite is one DVM Manager that looks after the others. It works like vCenter with ESXi hosts. Each machine still works by itself if the suite is off.

## Make a suite

1. Pick a machine that is always on, with a steady address.
2. Open **System**, then **Make this machine the suite**.
3. A **Machines** page appears.

On a new machine, choose **Only use it as the suite**. Nothing from DVM gets installed.

## Add a machine, before anything is installed on it

1. Open **Machines** and press **Add a machine**.
2. Check the address. It must be one the new machine can reach.
3. Copy the command it makes, and run it on the new machine.
4. The machine shows up on the page. Press **Set up**.
5. Choose its password, pick what it is for, and watch the install. All of it happens from the suite.

If the machine already has DVM Manager: **System**, then **Join a suite**, and paste the code.

## Where machines can be

Machines call out to the suite, so they work behind a home router. Only the suite's port, TCP 8443, has to be reachable.

## How it is locked down

- A code works once and lasts one hour.
- The code carries the suite's fingerprint. The new machine refuses to talk to anything else.
- Every machine keeps its own password. The suite asks you for it and never stores it.
- Signing in to the suite alone does not open any machine or its keys.
- DVM Manager does not get free run of a machine. It may start and stop the DVM programs, and run three fixed jobs: install, free the serial port, and reboot.

If you put the suite on the internet, use a long password and keep the system updated.

## Move the FNE to a server later

1. On the old machine: **System**, then **Download backup**.
2. On the server: install the FNE, then **Restore** from that file.
3. On the server: **Network**, then **Connect another site**, to make a join code.
4. On the old machine: **Network**, then **Move the FNE to a server**, and paste it.

A join code connects a site to an FNE. A suite code connects a machine to the suite. They are different.

## Remove a machine

**Machines**, then **Remove**. The machine keeps running. The suite just forgets it.
