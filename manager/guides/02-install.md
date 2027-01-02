# Install on a Pi or server

You need Raspberry Pi OS, Debian or Ubuntu, 64-bit. A Pi 4 is a good choice for a site.

## The first machine

1. If you have a hotspot hat, seat it on the pins with the power off.
2. Sign in to the machine by SSH.
3. Run these. If git asks for a sign-in, make a GitHub access token for `dvm-suite` with read-only **Contents** access, and use it as the password.

```
sudo apt install -y git
git clone -b dvm-manager https://github.com/megahertzok/dvm-suite
cd dvm-suite/manager
sudo ./install.sh
```

4. It prints a web address and a setup code. Open the address on your computer or phone.
5. Your browser warns about the certificate once. The machine made its own, so that is expected.
6. Enter the setup code and choose a password. Write it down, because it also locks your keys.

Only DVM Manager is installed so far.

## Add what this machine should do

1. Open **Applications**. On a new machine, the first page is the same list.
2. Press **Install** on one. It downloads the ready-made program from GitHub, checks it, and shows the progress. If there is none for your machine it builds it, which is slow on a Pi. You can close the page and come back.
3. Answer the few questions that follow:
   - **DVM-FNE**: a name for the machine, and whether you want DVM-EKC too.
   - **DVM-Host**: the board, a frequency you are licensed for, and the NAC. If DVM-FNE is on the same machine, they connect by themselves. If not, paste a join code from the machine that has it.
   - **DVM-EKC**: nothing. It turns on inside DVM-FNE.
4. Read DVM's terms and accept them. It will not start without that.
5. With a hat, it offers a reboot to free the Pi's serial port. Take it, then sign in again.

**It worked if** the DVM-FNE and Link circles are blue on **Overview**.

**Remove** takes an application off the menu and stops it. Its settings stay, so adding it again brings them back.

## Every machine after the first

Use DVM Center, and you never touch GitHub again. See *Run several machines from one page*.

## Options

| Option | Use it for |
|---|---|
| `--local-only` | Keeps the web page off the network. Reach it through an SSH tunnel. |
| `--port 9443` | A different web page port. |
| `--binaries DIR` | DVM programs you already built for this machine. |

## Update DVM Manager

Open **Updates** in the page. See the *Updates* guide. By hand:

1. Run `git pull` in `dvm-suite`, then `sudo ./install.sh` in its `manager` folder. Settings and keys stay.
2. Sign in again. That also unlocks the keys.
3. Open **Updates**. If the DVM programs say **Update needed**, press **Update and restart**.

## If the install stops

- **The build runs out of memory**: close other programs, or use a machine with more memory, then press **Try again**.
- **It cannot reach GitHub**: check the network and the clock. A wrong date breaks secure downloads.
- **The password is lost**: run `sudo dvm-manager reset-password`. See *Keys, and keeping them safe*.
- **The page does not open**: run `systemctl status dvm-manager` on the machine.
