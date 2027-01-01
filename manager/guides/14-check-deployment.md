# Check a deployment, or get help from an AI assistant

**Help**, then **Check this deployment**, grades the machine against these guides. Each line says pass, fail or not yet, and names the guide that covers it.

## Share it

1. Open **Help** and press **Check this deployment**.
2. Press **Copy**.
3. Paste it to the person or AI assistant helping you, along with a link to this repo.
4. Say what you were doing, and what happened instead.

The report leaves out keys, passwords, setup codes, radio names, radio IDs and network addresses. It does include the frequency, NAC and software versions. Read it before you post it in public.

## What an assistant needs

Point it at `AGENTS.md` in the `manager` folder. That file explains how the system fits together, how to verify each step, and which mistakes to look for. It works with any AI model that can read a link. If it cannot open the link, paste the file.

A private repo cannot be opened by someone else's assistant. For that, the repo or a copy of these guides has to be public.

## Check by hand

On the machine:

```
systemctl status dvm-manager dvmfne dvmhost
ls /opt/dvm/bin
cat /opt/dvm/bin/commit
tail -n 50 /var/log/dvm-job/install.log
tail -n 50 /var/log/dvm-job/firmware.log
sudo ls -la /etc/dvm
```

You should see the programs running, the DVM programs in the folder, a commit that starts with `a5ccc513`, an install log that ends in `JOB OK`, and files that only `dvm` can read.
