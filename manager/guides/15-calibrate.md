# Calibrate the board

Every hotspot board is a little off frequency. **Channel**, then **Calibrate**, finds out how much and corrects it. It takes one radio and a few minutes.

Your radio is the reference. Use one that is known to be on frequency, such as a recently aligned Motorola.

## Before you start

1. Update the hat firmware if **Updates** says it is old.
2. Let the board and radio run for 10 minutes. Frequency drifts as they warm up.
3. Put about 6 feet between them. Use low power, or a dummy load.

## Pick the frequency

Use the frequency the board runs on. If you calibrate on another one, pick one in the same band. The error grows in step with frequency, so DVM Manager scales the result to your channel. Your channel itself does not change.

## Receive: the board listens

Press **Start listening**, then transmit P25. The board steps through offsets until the signal goes bad on both sides, then takes the middle. That is more exact than hunting for the lowest error rate, which is flat across the good range.

There are three ways to transmit.

### The radio's own channel

Hold PTT for up to 45 seconds. If the radio times out, key up again and it goes on from there.

### APX Tuner

This is the best way, because you type in any frequency and the radio holds itself on.

1. Connect the radio to APX Tuner and read it.
2. Open **Performance Testing**, then **Transmitter Test Pattern**.
3. Set **Tx Frequency** to the frequency you picked, **Channel Spacing** to 12.5, and the pattern to the standard 1011 Hz tone.
4. Press **PTT Toggle** to start, and again to stop.

### Test mode on the radio

This needs no computer, but the radio only sends on Motorola's fixed test frequencies. The page picks the nearest one and carries the result over to your channel.

1. Turn the radio on. Within 10 seconds of the self test, press **Side Button 2** five times.
2. At **RF TEST**, press the orange top button.
3. **Side Button 2** steps through the test channels. **Side Button 1** steps through the modes.
4. Choose **AST**. In that mode the radio sends P25 voice.
5. Transmit into a dummy load.
6. Turn the radio off and on to leave.

| Test channel | VHF | UHF1 | UHF2 |
|---|---|---|---|
| F1 | 136.025 | 380.025 | 450.025 |
| F2 | 142.125 | 390.025 | 460.025 |
| F3 | 154.225 | 400.025 | 471.025 |
| F4 | 160.125 | 411.025 | 484.975 |
| F5 | 168.075 | 424.925 | 485.025 |
| F6 | 173.975 | 435.025 | 495.025 |
| F7 | | 445.025 | 506.025 |
| F8 | | 457.025 | 519.975 |
| F9 | | 469.925 | |

These are transmit frequencies in MHz, from Motorola's APX 5000/6000 Basic Service Manual (68012002028). Your model's manual has its own steps, and they can differ.

## Transmit: the radio listens

A one-antenna hat uses one oscillator for both directions. Press **Use the receive result** and you are normally done.

To measure it instead, use APX Tuner:

1. Open **Performance Testing**, then **Bit Error Rate**.
2. Set **Rx Frequency**, the **Standard Tone (Framed 1011)** pattern, C4FM, and **Continuous Operation** on. Start it.
3. Press **Key the board**. Step the offset down until Tuner passes 5%, and press **Mark low**.
4. Step up through the good range until it passes 5% again, and press **Mark high**.
5. The page sets the middle. Check that Tuner reads close to zero there, and finish.

While the board is keyed in calibration, DVM runs it at full power. Saving does not change your normal power.

## Prove it

- The error rate on **Overview** stays under 1%.
- The parrot talkgroup sounds clean. That also proves the radio hears the board.

## Does the radio hear the board at all?

1. Put the radio on a clear channel with the board's frequency, NAC 659 (293 hex) and talkgroup 1.
2. Open **All tools**, press **Start**, **P25 1011 Hz pattern**, then **Transmit**.
3. You should hear a steady tone. Press **Stop transmitting**, then **Finish**.

| Radio does this | Problem |
|---|---|
| Light on, clean tone | The signal path is good. If normal use fails, raise **RF power** on **Channel**, because this test runs at full power. |
| Light on, garbled or no tone | The board is off frequency. Calibrate it. |
| Nothing | Antenna, wrong jack, or the board's transmitter |

## If it does not work

| You see | Likely cause |
|---|---|
| No radio was heard | Wrong frequency, an analog channel, or the radio is too close. Encryption does not matter. |
| Errors stay over 1% at the best setting | Too close, too much power, or old hat firmware |
| Good receive, but the radio hears nothing | The radio expects a different NAC, or the transmit offset is off |

If the page closes, calibration stops within about a minute and dvmhost starts again. Transmitting always lets go after 3 minutes.

**All tools** opens every key in DVM's own calibration mode, for work with a service monitor.
