# DVM Suite

Web-based management and design tools for a [DVMProject](https://github.com/DVMProject) **P25 / DMR** radio network — an open-source Digital Voice Modem (DVM) system with an FNE core, dvmhost RF sites, Quantar/GTR stations, encryption (KMF/OTAR), and trunking. Built to sit close to how a Motorola P25 system behaves.

**Live site:** _enabled via GitHub Pages — see the repo's Pages settings for the URL._

> ⚠️ **Prototype / simulation.** Every page runs a live in-browser simulation seeded with sample data. The data models are shaped to map onto the real `dvmfne` REST + RPC API, but nothing here is connected to a live FNE yet. Not affiliated with the DVMProject or Motorola Solutions.

## Pages

| File | What it is |
|------|------------|
| [`index.html`](index.html) | Landing page / launcher |
| [`center.html`](center.html) | **DVM Center** — the unified console (ops, dispatch, map, sites, radios, talkgroups, recordings, alarms & emergency, messaging, reports/CDR, KMF/OTAR, users + passkeys, FNE/host config, P25 system parameters, zones, cluster & updates) |
| [`site.html`](site.html) | **dvmhost site manager** — on-box interface for a single RF site |
| [`system-map.html`](system-map.html) | Interactive map of the ~26 DVMProject repositories |
| [`connect.html`](connect.html) | How subscribers connect (DVM modems, Quantar/GTR over V.24 DFSI or IP, DIUs, full-trunking builds) |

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
