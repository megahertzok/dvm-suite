# Keys, and keeping them safe

## Two kinds

- **Voice keys** scramble talk. Radios on a channel share them. A rekey sends these.
- **UKEKs** belong to one radio each. You load a UKEK by cable once. It only protects a rekey.

## Everyday jobs

**Add a radio.** Radios, then **Add a radio**. It makes a unique UKEK and shows a load sheet for KFDtool.

**Change a voice key.**
1. Add the new key, with a new key ID and the same CKR.
2. Have every radio ask for a rekey.
3. When all of them have it, delete the old one.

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

**There is no password reset.** Lose it, and the keys are gone. Keep an export somewhere safe.

Someone with root on a running, unlocked machine can still read the keys. If the machine uses swap, encrypt it or turn it off.

## What encryption does not hide

The radio ID and talkgroup go out in the clear, even on an encrypted call. So does a talker alias, as far as we know. If your alias holds your name or call sign, leave over-the-air alias off in CPS. Use the names under **Radios** instead. They never leave your system.
