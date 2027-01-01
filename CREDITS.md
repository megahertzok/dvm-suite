# Credits and licenses

DVM Suite stands on other people's work. Our own code is under the [MIT license](LICENSE). The files listed below as copied or linked keep the license shown.

## DVMProject

[DVMProject](https://github.com/DVMProject) wrote the software that does the radio work: `dvmhost`, `dvmfne`, `dvmbridge`, `dvmpatch`, the modem firmware, and the V.24 adapter. Bryan Biedenkapp, N2PLL, and the DVMProject authors hold its copyright.

DVM Suite is a separate program. It is **not part of DVMProject, and DVMProject does not endorse or support it**. Please do not take DVM Suite problems to them.

| What we use | How | Their license |
|---|---|---|
| [dvmhost](https://github.com/DVMProject/dvmhost) | Downloaded from their GitHub and built on your machine. We do not ship their programs. One line is removed during the build to fix a crash. `manager/dvm-job` shows it. | GPL 2.0, parts GPL 3.0 |
| Example settings in `manager/templates` and `cfg` | Copied | GPL 2.0 |
| `manager/tests/radio.cpp` | Our test, linked with their library | GPL 2.0 or later |

Their license asks that you read their [usage guidelines](https://github.com/DVMProject/dvmhost). They say the software is for hobby use, and must never be used for public safety or life safety.

## Others

- DVM itself builds on work by Jonathan Naylor, G4KLX, and the [MMDVM](https://github.com/g4klx/MMDVM) community.
- [KFDtool](https://github.com/KFDtool/KFDtool) (MIT) defined the encrypted key file format that DVM and DVM Suite read.

## Names

DVM and Digital Voice Modem are DVMProject's names. ASTRO, APX, Quantar and GTR belong to Motorola Solutions. They are used here only to say what works with what.
