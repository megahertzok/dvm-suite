# Bridge audio, or patch talkgroups

Open **Bridge and patch**. Each one installs the first time you ask for it.

## Bridge a talkgroup to audio

1. Enter the talkgroup, and a radio ID for the bridge to talk as.
2. Choose where the audio goes:
   - **The network**: sends and receives raw audio by UDP. Tick **USRP format** for AllStar.
   - **A sound card**: pick the microphone and speaker.
3. Press **Turn on**.

For an encrypted talkgroup, enter the voice key ID, in decimal or hex. The bridge gets the key from the KMF. Remember that the audio coming out of the bridge is not encrypted.

## Patch two talkgroups

1. Enter the two talkgroups.
2. Tick **Both ways** if people on either side should hear each other.
3. Enter a key ID for each encrypted side.
4. Press **Turn on**.

Think before you patch an encrypted talkgroup to a clear one. Everything said on it goes out in the clear.

## Check it

- **Talkgroups and sites**, then **Sites**, should list BRIDGE or PATCH as connected.
- **Log** can show just that program.

Encryption here needs the FNE on the same machine, because that is where the keys are.
