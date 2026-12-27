# Torob Khaneh

Home search for Tehran, to rent or to buy. It answers one question: **is this listing worth its price?**

Torob compares shops that sell the same product. Every home is one of a kind, so there is no second seller to compare with. Torob Khaneh compares each listing with similar homes instead.

## What it does

- **Understands a plain Persian sentence**, such as «خرید خونه ۸۰ متری دو خوابه نارمک», and turns it into filters.
- **Reads listings live** from Kilid and Divar when you search. There is no listing database; pages are only kept in memory for a few minutes.
- **Compares each price** with the median price per square metre of similar homes: same district, similar size and, when known, similar age. With fewer than five similar homes it gives no opinion.
- **Turns deposit and rent into one monthly number.** The default is 3 million a month for every 100 million of deposit, and the user can change it. If only one of the two is given, the other counts as zero.
- **Warns** about prices far below similar homes, listings older than 45 days, and titles that disagree with the details.
- **Groups** listings that are probably the same home, and hides negotiable or placeholder prices.
- **Sorts** by best value, date or price.

## Run it locally

You need Python 3.12. There is nothing else to install.

```
python3 server.py            # then open http://localhost:4173
python3 -m unittest          # run the tests
```

## Code

| Path | Purpose |
|---|---|
| `khaneh/parse.py` | Understands the search sentence |
| `khaneh/kilid.py`, `khaneh/divar.py` | Read the two sources |
| `khaneh/rank.py` | Monthly cost, price comparison, duplicates, warnings and order |
| `khaneh/search.py` | Runs one search from start to finish |
| `server.py` | Web server, password and request limits |
| `public/index.html` | The web page |

## Put it online with Docker

You need a Linux server with at least 1 GB of RAM, Docker with the Compose plugin, ports 80 and 443 open, and a domain whose A record points to the server.

```
git clone https://github.com/ma9h9di/Torob-Khane.git torob-khaneh && cd torob-khaneh
cp .env.example .env && nano .env      # set the domain and a password of at least 10 characters
sudo docker compose up -d --build
```

Open `https://your-domain`. Any username works, with the password you set. Caddy gets the HTTPS certificate automatically.

If the server cannot reach Docker Hub, set `REGISTRY` in `.env` to your provider's mirror.

| Task | Command |
|---|---|
| Switch Divar off | Set `SOURCES=kilid` in `.env`, then `sudo docker compose up -d` |
| See errors | `sudo docker compose logs --tail 50 app` |
| Update | `git pull`, then `sudo docker compose up -d --build` |
| Stop | `sudo docker compose down` |

## Limits

- Divar's terms do not allow automated use. It is connected here only to demonstrate the idea; a real product needs an official partnership. Share the link and password only with people who need to see the demo.
- Prices are compared with other listings, not with completed deals.
- Divar's result list does not include the building year, so those homes are compared by district and size only.
