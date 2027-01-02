# Talkgroups, sites and other networks

## Add a talkgroup

1. **Talkgroups and sites**, then **Add a talkgroup**.
2. **Talkgroup**: number, name, description, on or off, parrot, and the groups it belongs to.
3. **Encryption**: one of three.
   - **Clear or encrypted**: radios choose.
   - **Encrypted only**: DVM-FNE drops a clear call on this talkgroup before any other site hears it. The radio that sent it hears nothing back. DVM calls this strapping.
   - **Clear only**: encrypted calls are dropped instead.
   Which key a radio uses is in the radio, under **Keys** and **Radios**; the FNE only checks whether a call is encrypted.
4. **Who may talk**: any radio on the list, or only the radios you tick. Filter the list by a radio group and press **Tick all shown** to allow a whole group. Radios that are not on the list go in the box below, by ID.
5. **Where it goes**: every connected site, only the sites you tick, or every site except them. **Always** sends the call to a site even when no radio there is on the talkgroup. **Preferred** wins when several sites could carry a call. **A different number at a site** renumbers the talkgroup on its way to that site.
6. **More**: affiliation, which is a trunking idea and carries a red **Trunking** tag on a conventional system.
7. Save. It works right away.

Tick several talkgroups to turn them on or off, change their encryption, group them or delete them together.

## Groups

Radios, talkgroups and voice keys can be put in groups, and a group can sit inside another. The **Groups** button on each page makes, renames, nests and deletes them; the list can be filtered by a group, which includes everything inside it; and ticking items lets you add them to groups together. Groups live in DVM Manager's own settings, not in DVM's files, so they change nothing on the air.

## Connect another site

1. On the FNE: **Talkgroups and sites**, then **Connect another site**. Enter an address the site can reach.
2. Forward UDP 62031 to the FNE if the site is outside your network.
3. On the site's machine, add DVM-Host under **Applications**, and paste the code.

The code carries the link password and key. Treat it like a password.

Bridges, patches and console channels on this machine are sites too, and the list shows them by name.

## Only let in machines you know

**Who may connect**, then **Only allow listed machines**. Whatever is connected now is listed first, so nothing gets cut off. A bridge, patch or console channel you add later is listed for you.

You can give a machine its own password there. You can also let it fetch voice keys, which a bridge, a patch or a console needs.

## Link to another network's FNE

1. Ask its owner for the address, port, an ID for your FNE, the password, and the link key.
2. **Talkgroups and sites**, then **Link to an FNE**, and enter them.

## Radio commands

**Radios** sends radio check, call alert, radio monitor, inhibit, uninhibit and rekey to one radio or to every radio you tick, at the site where the radio was last heard, and shows the answers under **Recent commands**. This needs DVM programs build 7 on the site (dvmhost passes them on a conventional channel; the released one drops them), build 8 on the FNE for **Rekey now**, and build 10 on both for **Radio monitor**.

Inhibit is for a radio you know is lost or stolen. It stops working until it gets an uninhibit, and its user sees nothing. For a radio you cannot reach, use **Lost or stolen** under **Manage** instead, then give the other radios new voice keys.

**Controls** has every command DVM's own tools offer, grouped by purpose: reports, counters, reloads, site control and more. Red ones ask you first. Radio ID boxes offer the names from the Radios page. The trunking ones carry a red **Trunking** tag; a conventional system does not need them.
