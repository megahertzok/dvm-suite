# Your first over-the-air rekey

The goal is one radio taking a voice key over the air that you never loaded by hand. Get clean voice first.

Use a radio you can afford to mess up. A rekey changes the keys inside it. Save its codeplug before you start.

## 1. Make the keys

1. If the menu has no **DVM-EKC**, add it under **Applications**.
2. Open **Keys** and press **Add a key**. Use a throwaway: name it Bench test, key ID `512` DEC (`200` HEX), CKR `200` DEC (`C8` HEX). Leave the key blank to get a random one.
3. Open **Radios** and press **Add a radio**. Enter its radio ID and a name.
4. Keep the load sheet open. It has everything you type in the next step.

Do not add your real voice keys yet. The KMF sends a radio every AES-256 key it is allowed to have.

## 2. Load the UKEK

In KFDtool, use the **P25 KFD** menu. Check whether each box there wants decimal or hex. The load sheet shows both.

1. **Keyload**: CKR `61440` DEC (`F000` HEX), key type **KEK**, the key ID from the load sheet, **AES-256**. Paste the key and press **Load**.
2. **RSI Configuration**: set the radio's RSI to its radio ID. DVM ignores the radio if they differ.
3. **KMF Configuration**: set the KMF RSI to the KMF ID on the load sheet.
4. **View Key Info**: check that CKR 61440 dec (F000 hex) is there, and CKR 200 dec (C8 hex) is not.
5. Turn the radio off and on.

## 3. Program the radio

These are APX CPS names. A question mark means it is a best guess, so write down what you chose.

| Where | Setting |
|---|---|
| Secure Wide | **Infinite UKEK Retention: on.** Infinite Key Retention: off. CPS allows only one. Secure Operation: Hardware. OTAR Operation: one that includes ASTRO. User Selectable Rekey Request: on. |
| ASTRO OTAR Profile | Individual ASTRO OTAR Radio ID: the radio ID. Both security levels: Basic (?). |
| Data Profiles | Conventional. Packet Data Mode: FNE (?). ARS: Disabled. |
| Conventional System | The radio ID, and that data profile. |
| Conventional Personality | Strapped secure, that OTAR profile, and the key slot with CKR 200 dec (C8 hex). |
| Menu or a button | Rekey Request. |

With Infinite UKEK Retention, a battery change clears the voice keys and keeps the UKEK, so the radio can ask for its keys again. With both settings off, everything is gone about 30 seconds after the battery comes out, and the radio needs the keyloader.

Load the UKEK after you write this codeplug, not before. To prove it stuck, take the battery out for two minutes, then ask for a rekey.

## 4. Ask for the rekey

1. Press PTT on the encrypted channel. It should fail, because the radio has no key yet. That is what you want.
2. Open **Rekeying** here.
3. On an APX portable, find **Reky** in the menu, press the button under it, then PTT.
4. Hold still for up to a minute.

You should see, in order: the radio asked, it answered the warm start, the temporary key was accepted, it answered the rekey, key 512 dec (0200 hex) was accepted, and it switched to the new keys.

**It worked if** the encrypted channel talks now. The radio has its keys as soon as the key is accepted. The switch message after that only closes the rekey.

Motorola's guides say a failed rekey gives a bad-key tone and **Rekey fail**. They do not say what the radio shows when it works.

## If it does not

| You see | Likely cause | Try |
|---|---|---|
| Nothing at all | OTAR or data is off in the codeplug, or no UKEK | Steps 2 and 3 |
| Data in the log, but no request | The radio is using IP | Turn on rekeying over IP. See the next guide. |
| Calling a different KMF ID | An RSI does not match | Redo both RSIs in step 2 |
| No answer to the warm start | The radio cannot hear the board | Retune, and try the parrot |
| Radio missed some blocks, sent just those again | Part of the message was lost on the air | Nothing. It tries up to 4 times. |
| The temporary key is rejected | The UKEK does not match | Show the load sheet and load it again |
| The temporary key is accepted, then the voice key fails to decrypt | The DVM build is old | **Updates**, then **Update and restart** |
| The key is accepted, but the radio never switches | DVM programs older than build 6 never sent that message | **Updates**, then **Update and restart** |
| The radio switched, then sits on Please Wait | It is waiting for the KMF to say the update is over. Builds before 10 never did. | **Updates**, then **Update and restart**. Check **Tell radios the update is over** is on under Key settings. |
| "Warm start sent again (2/3)", then nothing | The radio is not hearing the site, or is slow. An APX NEXT takes about 12 seconds to answer. | Under **Key settings**, **Keep trying**: a longer lead-in (400 ms), resend after silence, and **Answer a request for missing blocks with the whole packet**. The page keeps trying on its own every 10 minutes. |
| Rekey sent, received in full, no answer, after the FNE was restarted | Message-number replay: builds before 10 started counting again at 3, and the radio drops a number lower than one it has seen under that key | **Updates**, then **Update and restart**. Until then, leave Warm start on: its temporary key is new each time. |
| Radio asked, but says it has no UKEK | The UKEK was erased, never loaded, or lost with a battery change because Infinite UKEK Retention was off | Load it again from the load sheet, then read the radio back to check CKR 61440 dec (F000 hex) is there |
| The radio says denied, and the KMF has no UKEK | No UKEK for that radio ID | **Radios**, **Manage**, **New UKEK**, then load it |
| Ran out of time while blocks were being lost | Weak signal partway | Stand 10 to 20 feet away with both antennas on, get errors under 1%, and retry |

Still stuck? Turn on **Detailed log** under **Key settings**, try once more, and read the log.

## Starting it from here

With DVM programs build 8, the KMF can start a rekey itself: **Radios**, **Manage**, **Commands**, **Rekey now** sends a warm start to that radio, and the Rekeying page follows it from there. Tick several radios and press **Rekey now** in the bar to do them in turn.

Motorola's Secure Communications guide says a conventional radio only takes a rekey right after it sends data or finishes an inbound call, and tries at most once every 10 minutes. So a radio that is idle may not answer **Rekey now**. **Rekey when heard** queues it instead: the next time the radio sends data, finishes a call or answers a radio check, the warm start goes out. A radio that answers **Unable to Decrypt** to a call, or whose rekey fails partway, is queued by itself, and the queue is also tried on a timer, every 10 minutes up to 48 times unless you change that under **Key settings**. The queue is under **Recent commands** on the Radios page, with the count of tries, where you can also stop waiting.

Within one rekey, nothing is sent just once. The KMF sends the warm start and the keys up to 3 times each, 30 seconds apart; the site sends a packet again when the radio has said nothing for 12 seconds, and sends it 4 times before giving up. All of those are under **Keep trying** on Key settings. Raise the lead-in, or turn on whole-packet resends, for a radio that misses blocks on a clean signal.
