# Talkgroups, sites and other networks

## Add a talkgroup

1. **Talkgroups and sites**, then **Add a talkgroup**.
2. Give it a number and a name.
3. Choose **Encrypted only** to keep clear calls off it.
4. Save. It works right away.

**Routing rules** decide which sites get it, which radios may talk on it, and whether a site uses a different number for it.

## Connect another site

1. On the FNE: **Talkgroups and sites**, then **Connect another site**. Enter an address the site can reach.
2. Forward UDP 62031 to the FNE if the site is outside your network.
3. On the site's machine, add DVM-Host under **Applications**, and paste the code.

The code carries the link password and key. Treat it like a password.

## Only let in machines you know

**Who may connect**, then **Only allow listed machines**. Whatever is connected now is listed first, so nothing gets cut off.

You can give a machine its own password there. You can also let it fetch voice keys, which a bridge, a patch or a console needs.

## Link to another network's FNE

1. Ask its owner for the address, port, an ID for your FNE, the password, and the link key.
2. **Talkgroups and sites**, then **Link to an FNE**, and enter them.

## Direct commands

**Controls** has every command DVM's own tools offer: reports, counters, reloads, site control and more. Red ones ask you first.

**Radio check, page and inhibit do nothing on a conventional channel.** DVM accepts them, then drops them before they reach the air. Do not count on inhibit to stop a lost radio. Use **Radios**, **Manage**, **Lost or stolen**, then give the other radios new voice keys.

The trunking ones are at the bottom. A conventional system does not need them.
