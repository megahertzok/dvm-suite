# Connect it to other systems

Open **Integrations**. Keys, passwords and settings never go out this way.

## MQTT

DVM Manager publishes. It never takes commands from MQTT.

1. Enter the broker's address and turn it on.
2. Subscribe to `dvm/#`.

| Topic | When | Carries |
|---|---|---|
| `dvm/NAME/online` | It connects or drops | `online` or `offline`, kept by the broker |
| `dvm/NAME/health` | A circle on Overview changes | Every check and its state, kept by the broker |
| `dvm/NAME/call` | A call starts or ends | radio, talkgroup, site, seconds |
| `dvm/NAME/rekey` | Each step of a rekey | radio, step, state, text |
| `dvm/NAME/unidentified` | DVM could not name a message | the log line |

`NAME` is the machine's name. Use TLS if the broker is not on your own network.

## Syslog

Sends each log line to your log server by UDP or TCP, in the standard format (RFC 5424). Plain syslog is not encrypted, so keep it on a network you trust.

## The API

Everything the page does goes through a JSON API at `/api/`. Another program uses an access token.

1. **Integrations**, then **New token**. Copy it, because it shows once.
2. Read something:

```
curl -k -H "Authorization: Bearer YOUR_TOKEN" https://MACHINE:8443/api/overview
```

3. Reload the radio list, with a token that may send commands:

```
curl -k -H "Authorization: Bearer YOUR_TOKEN" -d '{"id":"fne-rl-rid","values":{}}' https://MACHINE:8443/api/control/run
```

| Path | Gives you |
|---|---|
| `/api/overview` | The checks on Overview, calls, error rates, connected sites |
| `/api/rekeys` | Every rekey attempt, step by step |
| `/api/radios` | Radios and whether each is ready |
| `/api/network` | Talkgroups, sites, counters |
| `/api/log` | Recent log lines |
| `/api/unknown` | Messages DVM could not name |
| `/api/system` | What is installed |
| `/api/control` | Every command and the values it needs |
| `/api/control/run` | Sends one command |

Errors come back as `{"error": "..."}`. A token can never reach keys, settings, files or installs, or send a command that disables a radio.

`-k` skips the certificate check, because the machine made its own. On a network you do not trust, save the machine's certificate and pass it with `--cacert` instead.
