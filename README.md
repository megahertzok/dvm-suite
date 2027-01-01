# DVM Suite

Web-based management and design tools for a [DVMProject](https://github.com/DVMProject) **P25 / DMR** radio network — an open-source Digital Voice Modem (DVM) system with an FNE core, dvmhost RF sites, Quantar/GTR stations, encryption (KMF/OTAR), and trunking. Built to sit close to how a Motorola P25 system behaves.

**Live site:** _enabled via GitHub Pages — see the repo's Pages settings for the URL._

> **DVM Manager is real.** It runs on your Pi or server and controls the actual FNE, KMF and hotspot. The other pages are still an in-browser simulation with sample data. Not affiliated with the DVMProject or Motorola Solutions.

## Pages

| File | What it is |
|------|------------|
| [`index.html`](index.html) | Landing page / launcher |
| [`manager/`](manager/README.md) | **DVM Manager**: the real web interface, with installer. [`manager-preview.html`](manager-preview.html) is the same page with sample data |
| [`center.html`](center.html) | **DVM Center** — the unified console (ops, dispatch, map, sites, radios, talkgroups, recordings, alarms & emergency, messaging, reports/CDR, KMF/OTAR, users + passkeys, FNE/host config, P25 system parameters, zones, cluster & updates) |
| [`site.html`](site.html) | **dvmhost site manager** — on-box interface for a single RF site |
| [`system-map.html`](system-map.html) | Interactive map of the ~26 DVMProject repositories |
| [`connect.html`](connect.html) | How subscribers connect (DVM modems, Quantar/GTR over V.24 DFSI or IP, DIUs, full-trunking builds) |

Add your machines under **Your machines** on the landing page. DVM Center and the site manager then link each page to the matching live one (`live.js`).

## Sample data

- **Embedded demo data** — each page seeds its own simulation (sites, radios, talkgroups, calls, keys, logs) in the browser via `localStorage`. No backend needed.
- **`cfg/`** — the DVMProject's own example configuration files (`config`, `fne-config`, `bridge`, `patch`, `talkgroup_rules`, `adj_site_map`, `peer_list`, `rid_acl`), included for reference and used to ground the config generators.

## Running locally

Pure static HTML — no build step. Open `index.html` in a browser, or serve the folder:

```bash
python3 -m http.server 8080
# then open http://localhost:8080
```

## Notes

- Map tiles, remote fonts, downloads, and WebAuthn are simulated or drawn locally because the original artifact sandbox blocked them; on GitHub Pages some of those (e.g. real fonts) could be wired up later.
- `DVM`, `dvmhost`, `dvmfne` are part of the open-source DVMProject (GPL). `P25` and `ASTRO 25` are terms of Motorola Solutions. This project is independent and unaffiliated.
