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

**Dispatch** turns this page into a console. Each channel is one of the FNE's talkgroups, with a bridge of its own made for you, that carries it as plain audio to and from the browser over a WebSocket on the same address as the page.

### Setting it up

1. **Set up**, then **Console**: give the console a radio ID. Every channel talks as that radio. If a talkgroup allows only listed radios, put this ID on the radio list too.
2. **Channels**: pick a talkgroup from the list and, for an encrypted one, its key from the key list. Nothing is typed in. The channel takes the talkgroup's name unless you give it another. An encrypted-only talkgroup refuses a channel without a key, because the FNE would drop everything the console said.
3. **Pages**: an alert page is one or two tones, the way a station alert works. Name it, give each tone a frequency and a length, and tick the channels it always goes to, or leave them unticked to send it wherever is selected at the time. The frequency boxes offer the Quik-Call II reed tones; type any other.

### At the desk

- **Listen** first. The browser asks for the microphone once.
- **Select** a channel by clicking its name. The selected channel plays on the **select speaker**; every other channel is summed on the **unselect speaker**. Under **Audio**, point each speaker at a different output on the computer, so the selected channel can be on a headset and the rest on a desk speaker. Browsers that cannot choose outputs play both on the default.
- **Transmit** holds the selected channel, plus any channel with **Simul** ticked, so one transmission goes out on several talkgroups. **Space** does the same; a footswitch that presses Space is a transmit pedal. The small **PTT** on a channel transmits on that one alone.
- **Alert**, **Warble** and **Pulse** send a tone for as long as you hold them, with the microphone muted and the tone heard at the desk. **Send page** sends the page's tones on its channels and stops by itself; speak after it.
- **Replay** plays the last call on that channel again, on the select speaker.
- A channel with a call on it turns blue and names the radio; one you are transmitting on turns red. Each channel has its own volume and mute.
- **Emergency**: when a radio on a channel presses its orange button (an emergency alarm) or keys up in emergency (an emergency call), a red banner names it, the channel throbs, and the select speaker beeps. The radio itself is answered over the air by dvmhost the moment the alarm is heard; that is the acknowledgment its screen waits for, and it needs DVM programs build 10 on a simplex site. On the console the alarm stays up until someone presses **Acknowledge**, which writes who and when into the history, and comes down with **Clear** or when the radio clears its own emergency. **Monitor** opens the radio's microphone for 10, 20 or 30 seconds, heard as an ordinary call, with nothing shown on the radio. The emergency comes from the site's log: this machine's own, or a site that logs through the FNE.
- **Cross-mute other consoles** stops another console's transmissions from playing here, which matters when two desks are in earshot.
- **Patch** ties two channels together with a DVM-Patch made on the spot, for every radio on the system, until you unpatch. It shows under Bridges and patches too.
- **History** lists calls as they end, with the talker's name and length, and emergencies in red. Clicking one selects its channel.

Audio is 8 kHz, 16-bit, 20 ms at a time, which is what the vocoder works in. The console needs the page at an https address, because browsers only give the microphone to one; your own network's address and the remote address both qualify. Several browsers can be open at once; each hears everything, and a transmission from one is marked on the others.

What it is not: a trunking console, a recorder beyond the last call, or a replacement for DVM's own console programs. It does not call-alert or inhibit radios; use **Radios** for that.

## Check it

- **Talkgroups and sites**, then **Sites**, lists each bridge, patch and console channel by name, with its site ID.
- **Log** can show just the bridges or just the patches. Every copy's lines are there, with its ID in the file name.
- **Every setting** has a page per bridge and patch, and **System** has each one's file.

Encryption in any of these needs DVM-FNE on the same machine, because that is where the keys are.

## Ports

A bridge you add listens on the receive port you give it (32001 by default) and sends to the address and port you give it. Console channels use ports from 35001 up on this machine only, two per channel, and you never need to touch them.
