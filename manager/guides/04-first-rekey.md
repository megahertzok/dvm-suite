# Your first over-the-air rekey

The goal is one radio taking a voice key over the air that you never loaded by hand. Get clean voice first.

Use a radio you can afford to mess up. A rekey changes the keys inside it. Save its codeplug before you start.

## 1. Make the keys

1. Open **Keys** and press **Add a key**. Use a throwaway: name it Bench test, key ID `0200`, CKR `200`. Leave the key blank to get a random one.
2. Open **Radios** and press **Add a radio**. Enter its radio ID and a name.
3. Keep the load sheet open. It has everything you type in the next step.

Do not add your real voice keys yet. The KMF sends a radio every AES-256 key it is allowed to have.

## 2. Load the UKEK

In KFDtool, use the **P25 KFD** menu.

1. **Keyload**: CKR `61440`, key type **KEK**, the key ID from the load sheet, **AES-256**. Paste the key and press **Load**.
2. **RSI Configuration**: set the radio's RSI to its radio ID. DVM ignores the radio if they differ.
3. **KMF Configuration**: set the KMF RSI to the KMF ID on the load sheet.
4. **View Key Info**: check that CKR 61440 is there, and CKR 200 is not.
5. Turn the radio off and on.

## 3. Program the radio

These are APX CPS names. A question mark means it is a best guess, so write down what you chose.

| Where | Setting |
|---|---|
| Secure Wide | Secure Operation: Hardware. OTAR Operation: one that includes ASTRO. User Selectable Rekey Request: on. |
| ASTRO OTAR Profile | Individual ASTRO OTAR Radio ID: the radio ID. Both security levels: Basic (?). |
| Data Profiles | Conventional. Packet Data Mode: FNE (?). ARS: Disabled. |
| Conventional System | The radio ID, and that data profile. |
| Conventional Personality | Strapped secure, that OTAR profile, and the key slot with CKR 200. |
| Menu or a button | Rekey Request. |

## 4. Ask for the rekey

1. Press PTT on the encrypted channel. It should fail, because the radio has no key yet. That is what you want.
2. Open **Rekeying** here.
3. On an APX portable, find **Reky** in the menu, press the button under it, then PTT.
4. Hold still for up to a minute.

You should see, in order: the radio asked, it answered the warm start, the temporary key was accepted, it answered the rekey, key 0200 was accepted, and it switched.

**It worked if** the encrypted channel talks now.

## If it does not

| You see | Likely cause | Try |
|---|---|---|
| Nothing at all | OTAR or data is off in the codeplug, or no UKEK | Steps 2 and 3 |
| Data in the log, but no request | The radio is using IP | Turn on rekeying over IP. See the next guide. |
| Calling a different KMF ID | An RSI does not match | Redo both RSIs in step 2 |
| Never answered the warm start | The radio cannot hear the board | Retune, and try the parrot |
| Failed to decrypt | The UKEK does not match | Show the load sheet and load it again |
| Never confirmed the keys | Weak signal partway | Get errors under 1% and retry |

Still stuck? Turn on **Detailed KMF log** under **Network**, try once more, and read the log.

DVM cannot push a rekey. The radio has to ask.
