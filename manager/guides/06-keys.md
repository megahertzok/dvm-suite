# Keys, and keeping them safe

Keys belong to **DVM-EKC**. If **Keys** is not in the menu, add DVM-EKC under **Applications**.

## Two kinds

- **Voice keys** scramble talk. Radios on a channel share them. A rekey sends these.
- **UKEKs** belong to one radio each. You load a UKEK by cable once. It only protects a rekey.

## Everyday jobs

**Add a radio.** Radios, then **Add a radio**. It makes a unique UKEK and shows a load sheet for KFDtool.

**Change a voice key.**
1. Pick a quiet time. A radio holds one key per CKR, so radios with the new key cannot talk to radios still on the old one.
2. Delete the old key, then add the new one with a new key ID and the same CKR.
3. Have every radio ask for a rekey, and check each one off under **Rekeying**.

**Limit what a radio gets.** Radios, **Manage**, then tick only the voice keys it may have.

**A radio is lost or stolen.**
1. Radios, **Manage**, then **Lost or stolen**. That shuts it out and destroys its UKEK.
2. It still holds the voice keys already in it. Make new voice keys and rekey the others. That is what really cuts it off.

**Bring keys from KFDtool.** Keys, then **Import from KFDtool**. Export works the other way.

## How they are protected

1. Keys sit in an encrypted KFDtool container on the card.
2. DVM wants that container's password in its settings file. Here, that file only holds a placeholder.
3. The real password is sealed under your sign-in password.
4. After you sign in, the working copy lives in memory only. Turn the power off and it is gone.

So after a power cut, voice works but rekeying waits until someone signs in.

Keys on the screen look grouped, but the gaps are not spaces. Copy them any way you like and KFDtool takes them.

## Reset a lost password

You need the machine's own Linux account, by SSH or with a keyboard. **Do not reboot it first.** A reboot locks the keys.

1. Connect: `ssh you@your-machine`
2. Run `sudo dvm-manager reset-password`
3. Type the new password twice. It does not show as you type.
4. Sign in to the page with it.

What happens to the keys:

| The keys are | When | What the command does |
|---|---|---|
| Unlocked | Someone signed in since the last power-on | Keeps every key, and locks them with the new password |
| Locked | Nobody has signed in since the last power-on | Says so and stops, unless you type `START OVER` |

`START OVER` begins an empty key file, and every radio then needs a new UKEK loaded by keyloader. The old files stay in `/etc/dvm`, ending in `.locked-` and the date, in case the password turns up.

Backups made before a reset still open with the password from back then. Keep an export somewhere safe.

Someone with root on a running, unlocked machine can still read the keys. If the machine uses swap, encrypt it or turn it off.

## What encryption does not hide

The radio ID and talkgroup go out in the clear, even on an encrypted call. So does a talker alias, as far as we know. If your alias holds your name or call sign, leave over-the-air alias off in CPS. Use the names under **Radios** instead. They never leave your system.
