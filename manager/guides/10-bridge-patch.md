# Bridges, patches and the dispatch console

DVM's bridge carries one talkgroup, and its patch one pair of talkgroups. DVM Manager runs as many copies as you need. Each copy is its own process with its own settings file, its own log and its own site ID (100901 and up), and DVM Manager starts it at boot, restarts it if it dies, and stops it with itself. Nothing here is a systemd unit any more. The single bridge and patch of older versions carry over on the first start, with their settings.

Both programs install the first time you add one, under **Applications** or from the page itself.

## Bridge a talkgroup to audio

Open **Bridges and patches** and press **Add a bridge**.

1. Enter the talkgroup, and a radio ID for the bridge to talk as.
2. Choose where the audio goes:
   - **The network**: sends and receives raw audio by UDP. Tick **USRP format** for AllStar. Each bridge needs its own receive port.
   - **A sound card**: pick the microphone and speaker.
3. Press **Add and start**.

For an encrypted talkgroup, enter the voice key ID, in decimal or hex. The key must be under **Keys** on this machine's DVM-FNE; the bridge fetches it from the KMF and DVM Manager sets the algorithm (AES-256, DES or ARC4) from the key file. Remember that the audio coming out of the bridge is not encrypted.

## Patch two talkgroups

Press **Add a patch**.

1. Enter the two talkgroups.
2. Tick **Both ways** if people on either side should hear each other.
3. Enter a key ID for each encrypted side.
4. Press **Add and start**.

Think before you patch an encrypted talkgroup to a clear one. Everything said on it goes out in the clear.

## The dispatch console

**Dispatch** turns this page into a console. Each channel is a bridge of its own, made for you, that carries one talkgroup as plain audio to and from the browser over a WebSocket on the same address as the page.

1. Press **Set it up** and give the console a radio ID. Every channel talks as that radio. If a talkgroup allows only listed radios, put this ID on the radio list too.
2. **Add a channel** for each talkgroup: number, name, mode and voice key ID.
3. Press **Listen**. The browser asks for the microphone the first time you transmit.
4. Hold **Push to talk**, or click a channel and hold **Space**. The card of a channel with a call on it turns blue and names the radio; yours turns red while you transmit.

Audio is 8 kHz, 16-bit, 20 ms at a time, which is what the vocoder works in. The console needs the page at an https address, because browsers only give the microphone to one; your own network's address and the remote address both qualify. Several browsers can be open at once; each hears everything, and a transmission from one is marked on the others.

What it is not: a trunking console, a recorder, or a replacement for DVM's own console programs. It does not patch, page or inhibit; use **Radios** for that.

## Check it

- **Talkgroups and sites**, then **Sites**, lists each bridge, patch and console channel by name, with its site ID.
- **Log** can show just the bridges or just the patches. Every copy's lines are there, with its ID in the file name.
- **Every setting** has a page per bridge and patch, and **System** has each one's file.

Encryption in any of these needs DVM-FNE on the same machine, because that is where the keys are.

## Ports

A bridge you add listens on the receive port you give it (32001 by default) and sends to the address and port you give it. Console channels use ports from 35001 up on this machine only, two per channel, and you never need to touch them.
