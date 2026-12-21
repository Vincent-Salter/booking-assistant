# Putting the demo on pivix.app

> pivix.app now shows a different project, and this demo runs on a Mac. The steps below still work for any domain you own: put its name wherever they say pivix.app, and run the setup with `DOMAIN=your.domain`.

One small Linux server runs everything:

    visitor ──HTTPS──> Caddy ──> web.py (the page and the chat) ──> llama-server (your tuned model, GGUF)
                       :443      127.0.0.1:8000        │            127.0.0.1:8080
                                                        └──> clinic server (the made-up clinic's diary)

Only Caddy can be reached from outside. It gets and renews the HTTPS certificate by itself.

**What you need:** a server running **Ubuntu 24.04** with **4 CPUs and 8 GB of memory**, that you can log into as root
with an SSH key. The steps below use Hetzner as the example. Any provider that gives you that works the same way,
because the scripts only need Ubuntu and SSH.

Type every command on your Mac, in Terminal, from the project folder:

    cd ~/Documents/Projects/booking-assistant

## 1. Make an SSH key (once)

You don't have one yet. It is how you prove to the server that you are you, instead of a password.

    ssh-keygen -t ed25519 -C "pivix server"

Press Enter to accept where it goes. Choose a passphrase, which protects the key if your Mac is ever lost. Then show the
**public** half, the part that is safe to give out:

    cat ~/.ssh/id_ed25519.pub

Never share `~/.ssh/id_ed25519` itself, without `.pub`.

## 2. Create the server

In the Hetzner Cloud console: your project, then **Add Server**.

| Setting | Choose |
|---|---|
| Location | Any. Germany or Finland is fine for UK visitors |
| Image | **Ubuntu 24.04** |
| Type | Shared vCPU, **4 vCPU and 8 GB**: CAX21 (Arm) or CX33 (x86). The scripts work on both |
| Networking | IPv4 and IPv6 |
| SSH keys | **Add SSH key**, and paste the line `cat` showed you |
| Name | Anything, for example `pivix` |

Write down the **IPv4 address** it shows, and the IPv6 one. Below, `SERVER_IP` means the IPv4 address.

Check you can log in, then log out:

    ssh root@SERVER_IP
    exit

The first time, it asks whether to trust the server. Type `yes`.

## 3. Make the model file

The server runs your tuned model as one GGUF file. Make it with `serving/export_gguf.sh` (see `serving/`), and run the
test on that exact file with `check.py --llama` before you send it anywhere.

## 4. First deploy

    deploy/deploy.sh root@SERVER_IP --setup path/to/your-model.gguf

This copies the project and the model, then prepares the server: updates, a firewall, automatic security updates,
Node, llama.cpp (compiled on the server, which takes about 10 minutes), Caddy, and two services that start at every
boot. Running it again later is safe.

It ends by waiting for the demo to answer. The first start loads the model, so allow a minute or two.

## 5. Try it before anyone else can

Your domain still points at Render, so open a private tunnel to the new server instead:

    ssh -L 8000:127.0.0.1:8000 root@SERVER_IP

Leave that open, and visit http://localhost:8000 on your Mac. Book something. Ask a medical question. Turn on
**Under the hood**. Then press Ctrl+C in Terminal to close the tunnel.

Before the world sees the page, nothing yellow should be left:

    grep -n "todo" site/index.html

Fill in your own words, links and measured numbers (`site/results.json`), then send the change with
`deploy/deploy.sh root@SERVER_IP`.

## 6. Point pivix.app at the new server

Only do this once step 5 works. Until then, the old site keeps running.

At the company where you registered **pivix.app**, open its DNS settings.

1. If you can, first lower the TTL of the existing records to 300 seconds and wait an hour. Then the switch spreads in
   minutes rather than hours.
2. Change the records that point at Render:

   | Type | Name | Value |
   |---|---|---|
   | A | `@` (pivix.app itself) | your server's IPv4 address |
   | AAAA | `@` | your server's IPv6 address |
   | CNAME | `www` | `pivix.app` |

   Delete any other A, AAAA or ALIAS/ANAME records for `@`, and the old `www` record pointing at Render.
3. Within a few minutes Caddy notices and gets a certificate. `.app` addresses only work over HTTPS, so expect the site
   to show an error for those few minutes. To watch it happen:

       ssh root@SERVER_IP journalctl -u caddy -f

4. Open https://pivix.app and https://www.pivix.app. The second should take you to the first.

## 7. Stop paying Render

Once the new site is live, in the Render dashboard:

1. Open the **pivix** service. Under **Settings > Custom Domains**, remove pivix.app and www.pivix.app.
2. The service has a 1 GB disk holding the old backtesting record (`/var/data/pivix.db`). If you want to keep it,
   download it first, from the service's **Shell** tab.
3. Then suspend or delete the service. If it was created from `render.yaml` as a Blueprint, delete it there too,
   otherwise it may be created again.

## Updating later

| What changed | Command |
|---|---|
| Code, page text or results | `deploy/deploy.sh root@SERVER_IP` |
| A newly tuned model | `deploy/deploy.sh root@SERVER_IP path/to/new-model.gguf` |

Run the test on every new GGUF file before you send it.

## Looking after it

| To | Run |
|---|---|
| See whether it's healthy | `curl -s https://pivix.app/api/health` (an error status means something is wrong) |
| Read the logs | `ssh root@SERVER_IP journalctl -u booking-web -u llama-server -n 100` |
| Restart the demo | `ssh root@SERVER_IP systemctl restart booking-web` |
| Reboot after updates | `ssh root@SERVER_IP 'test -f /var/run/reboot-required && reboot'` |

The logs hold counts and errors only: never what visitors typed, and never their addresses. Caddy keeps no access log.
Security updates install themselves every day.

## The limits on the public demo

Set in `web.py` (`LIMITS`), each changeable with a flag or an environment variable:

| Limit | Value | Why |
|---|---|---|
| Message length | 400 characters | A booking never needs more |
| Messages per conversation | 14 | A booking takes 4 to 6 |
| Idle conversation closed after | 20 minutes | Frees the memory it holds |
| Conversations open at once | 24 | Each one holds a waiting thread |
| Per visitor address | 40 messages and 10 conversations an hour | One person can't use it all up |
| Whole site | 2,000 messages a day | A bot can't run the server flat out all day |
| Waiting for the model | 45 seconds, then "busy, try again" | The model answers one request at a time |

The practice diary is wiped every midnight (clinic time) and refilled with a few made-up appointments.

## If you host it somewhere else

`web.py` starts from one command, and every option can come from an environment variable, which is how platforms
such as Render configure things. It can also start llama.cpp itself:

    HOST=0.0.0.0 PROXY_HEADER=X-Forwarded-For LLAMA_SERVER=/path/to/llama-server MODEL_PATH=/path/to/model.gguf python3 web.py

The platform sets `PORT`. `PROXY_HEADER` must name the header in which that platform passes on the visitor's address:
check its documentation, because the per-visitor limits depend on it. The machine also needs Node 24 or later and a
`llama-server` program built for it, which on most platforms means a Docker image. That isn't written yet.
