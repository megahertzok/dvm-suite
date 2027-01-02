# DVM Manager and DVM Center

Web tools to install, run and troubleshoot a [DVMProject](https://github.com/DVMProject) P25 or DMR radio network.

**Built on DVMProject.** Their software does the radio work, and this puts a web page on it. DVM Manager and DVM Center are separate and unofficial. DVMProject and Motorola Solutions do not endorse or support it. See [CREDITS.md](CREDITS.md).

## Start here

1. Install [DVM Manager](manager/README.md) on a Pi or server. It installs everything else from its web page.
2. Follow the [guides](manager/guides). The same ones are inside the app, under **Help**.
3. Using an AI assistant? Send it a link to [manager/AGENTS.md](manager/AGENTS.md). It tells any model how this works and how to check your setup.

## What is real, and what is a demo

**DVM Manager is real.** It installs and runs actual DVM programs and radio boards. Any DVM Manager can be promoted to DVM Center, which manages the others. The other pages in this repository are simulations that run in your browser with sample data.

## Keeping up with DVM

Once a day, GitHub checks whether DVMProject has a new release. If so, it compares the release with what the page covers, builds it, runs every test, and opens an issue that lists what to add. Machines stay on the release that passed until the page is updated.

## How this repository is laid out

One repository, one version number, everything tested together. The applications are DVMProject's own programs, so there is no code here to split into a repository per application. What belongs to each one is in the table in [AGENTS.md](manager/AGENTS.md).

| Path | What it is |
|---|---|
| `manager/` | The real thing: DVM Manager and DVM Center. Installed machines update from this folder, so it must not move. |
| `manager/guides/` | The guides, also shown inside the app |
| `manager/fixes/` | Our patches to DVM |
| `.github/workflows/` | Tests, ready-made DVM programs, and the daily check for a new DVM release |
| `*.html`, `live.js`, `cfg/` | The earlier design prototypes, with made-up data. Kept because their addresses are public. |

## Prototype pages

| File | What it is |
|------|------------|
| [`index.html`](index.html) | Landing page / launcher |
| [`manager/`](manager/README.md) | **DVM Manager**: the real web interface, with installer. [`manager-preview.html`](manager-preview.html) is the same page with sample data |
| [`center.html`](center.html) | The **first DVM Center design**, a prototype: the unified console (ops, dispatch, map, sites, radios, talkgroups, recordings, alarms & emergency, messaging, reports/CDR, KMF/OTAR, users + passkeys, FNE/host config, P25 system parameters, zones, cluster & updates) |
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
- Our code is [MIT](LICENSE). Some files come from DVMProject and keep their GPL. See [CREDITS.md](CREDITS.md).
