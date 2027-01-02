# Remote access and passkeys

Optional. This puts DVM Manager or DVM Center at a web address you can open from anywhere. You sign in with a passkey: your phone or computer checks your face, fingerprint or PIN. There is no password to guess, and no port is opened on your router.

You only need it on one machine. If you have a DVM Center, set it up there.

## What you need

- A domain name that uses Cloudflare's DNS.

## Set it up

1. In the Cloudflare dashboard, open **Networking**, then **Tunnels**, and create a tunnel.
2. It shows an install command. Copy it. Do not run it.
3. On the tunnel's **Routes** tab, add a **Published application**: your address, such as `radio.example.com`, with the service URL `http://localhost:8445`.
4. In DVM Manager, open **Remote access**. Enter the address, paste the command or just the token, and your password. Press **Turn on**.
5. It installs `cloudflared` from Cloudflare and starts it. **View log** shows each step.

**It worked if** the page says **On**, and your address shows a **Sign in with a passkey** button.

If you started DVM Manager with `--port`, the service port is that number plus 2. The page shows the right one.

## Add a passkey

1. At home, on **Remote access**, press **Add a passkey**.
2. Open the link it makes on the phone or computer you will use. It works once, for 15 minutes.
3. Name the device and follow its prompt, then sign in.

Add a second one, in case you lose the first. A passkey belongs to one address, so if you change the address you have to add them again.

**Lost device:** at home, press **Remove** next to it. It is signed out at once.

## What only works at home

The public address refuses these, even after you sign in:

- your password, in any box
- showing, adding, importing or exporting a key, and load sheets
- adding a radio with a new UKEK
- join codes and DVM Center codes
- backups, and editing files by hand
- changing remote access, or adding a passkey

Cloudflare decrypts what passes through its tunnel, so nothing secret is sent that way. Secret settings show as empty there.

After a power cut, the keys stay locked until someone signs in with the password at home. Voice still works. Rekeying waits.

## How it works

| Part | Detail |
|---|---|
| Public listener | `127.0.0.1:8445`, plain HTTP, reachable only from the machine itself. It answers to the configured host name and nothing else, and only while remote access is on. |
| Tunnel | `dvm-tunnel.service`. Runs as its own throwaway user. |
| Token | `/etc/dvm-tunnel/token`, readable by root only. Handed to the service as a systemd credential. |
| Passkeys | WebAuthn, with user verification required. ES256, EdDSA or RS256. Public keys are in `/etc/dvm/passkeys.json`. They are not secret. |
| Sign-in | A cookie that works only at the public address, for 30 days after last use. The one from home does not work there, or the other way around. |

## If something is wrong

| You see | Try |
|---|---|
| Set up, but the tunnel is not connected | **View log**. Usually the token is for another tunnel, or the clock is wrong. |
| An error page from Cloudflare | Run `systemctl status dvm-tunnel`. If it is running, check the service URL. It must start with `http`, not `https`. |
| Not found | The address in DVM Manager differs from the one in Cloudflare. |
| The passkey is refused | It was made for another address, or it was removed. Add it again. |

By SSH, `sudo dvm-manager passkey` makes a link too.
