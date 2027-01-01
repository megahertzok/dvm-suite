# Install on a Pi or server

You need Raspberry Pi OS, Debian or Ubuntu, 64-bit. A Pi 4 is a good choice for a site.

## The first machine

1. If you have a hotspot hat, seat it on the pins with the power off.
2. Sign in to the machine by SSH.
3. The repo is private, so make a GitHub access token for `dvm-suite` with read-only **Contents** access.
4. Run these. Paste the token when git asks for a password.

```
sudo apt install -y git
git clone -b dvm-manager https://github.com/megahertzok/dvm-suite
cd dvm-suite/manager
sudo ./install.sh
```

5. It prints a web address and a setup code. Open the address on your computer or phone.
6. Your browser warns about the certificate once. The machine made its own, so that is expected.
7. Enter the setup code and choose a password. **There is no reset for it.** It also locks your keys.

Only DVM Manager is installed so far.

## Let it install DVM

1. Pick the radio side: a hotspot hat, a USB board, a V.24 board, or no radio.
2. Leave **Run the FNE and KMF here** ticked if this machine does everything.
3. Press **Next**. It downloads DVM from GitHub, builds it, and shows the progress. This is the slow part on a Pi. You can close the page and come back.
4. Enter a name, a frequency you are licensed for, and the NAC.
5. Read DVM's terms and accept them. It will not start without that.
6. With a hat, it offers a reboot to free the Pi's serial port. Take it, then sign in again.

**It worked if** the FNE and Link circles are green on **Diagnose**.

## Every machine after the first

Use the suite, and you never touch GitHub again. See *Run several machines from one page*.

## Options

| Option | Use it for |
|---|---|
| `--local-only` | Keeps the web page off the network. Reach it through an SSH tunnel. |
| `--port 9443` | A different web page port. |
| `--binaries DIR` | DVM programs you already built for this machine. |

## Update DVM Manager

1. Run `git pull` in `dvm-suite`, then `sudo ./install.sh` again. Settings and keys stay.
2. Sign in again. That also unlocks the keys.
3. Open **System**. If it says a newer DVM build is ready, press **Build it**. This takes as long as the first build did.
4. Restart **FNE** and **dvmhost** there, so they run the new build.

## If the install stops

- **The build runs out of memory**: close other programs, or use a machine with more memory, then press **Try again**.
- **It cannot reach GitHub**: check the network and the clock. A wrong date breaks secure downloads.
- **The page does not open**: run `systemctl status dvm-manager` on the machine.
