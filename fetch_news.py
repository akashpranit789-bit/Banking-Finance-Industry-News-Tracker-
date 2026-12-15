import json, os, re, urllib.request, urllib.parse, xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from datetime import datetime, timezone, timedelta

KEEP_DAYS = 30
CATS = {
 "Credit & Debt": r"\b(ratings?|downgrad\w*|upgrad\w*|crisil|icra|india ratings|default\w*|npa|loans?|borrow\w*|debts?|lenders?|banks?|restructur\w*|nclt|insolven\w*|ibc|moratorium|bonds?|ncds?|debentures?|fund ?rais\w*|sarfaesi|credit|liquidity|repay\w*|working capital|refinanc\w*)\b",
 "Results & Guidance": r"\b(results?|q[1-4]|quarter\w*|profit|revenue|ebitda|loss|earnings|guidance|dividend|margins?|turnover|order book)\b",
 "Legal & Regulatory": r"\b(sebi|enforcement directorate|cbi|raids?|tax|gst|fraud|penalt\w*|court|litigation|probe|show.?cause|fine[ds]?|tribunal|nclat|arrest\w*|cci|pollution)\b",
 "Deals & Expansion": r"\b(acqui\w*|merger|demerger|stake|ipo|expansion|capex|plant|orders?|contracts?|joint venture|invest\w*)\b",
 "Management & Governance": r"\b(resign\w*|appoint\w*|ceo|cfo|md|directors?|promoters?|pledg\w*|auditors?|board|governance)\b",
 "Operations & Supply": r"\b(strikes?|lockout|fire|shut ?down|recall|supply|raw material|export\w*|tariffs?|capacity|demand|disruption|commodity|steel|aluminium|price hike)\b",
}
RED = re.compile(r"\b(downgrad\w*|default\w*|fraud|insolven\w*|nclt|bankrupt\w*|raids?|probe|arrest\w*|penalt\w*|show.?cause|auditor resign\w*|pledg\w*|wilful|liquidat\w*|lockout|recall|going concern|winding up|wound up|attach\w*|sarfaesi|npa|shut ?down|fire)\b", re.I)
NOISE = re.compile(r"share price|stocks? to (buy|watch)|target price|technical|intraday|multibagger|sensex|nifty|buy or sell|trading ideas|stock in focus|stocks? in news", re.I)
NEG = re.compile(r"\b(fall\w*|drop\w*|slump\w*|loss\w*|declin\w*|downgrad\w*|default\w*|fraud|probe|penalt\w*|weak\w*|miss\w*|plunge\w*|crisis|delay\w*|shut\w*|strike|fire|raid\w*|resign\w*)\b", re.I)
POS = re.compile(r"\b(upgrad\w*|jump\w*|surge\w*|record|wins?|bags?|approv\w*|expansion|beats?|growth|raises?|gains?|rises?|profit rise)\b", re.I)

def classify(title, scope):
    cats = [k for k, p in CATS.items() if re.search(p, title, re.I)]
    red, noise = bool(RED.search(title)), bool(NOISE.search(title))
    if noise and not cats: cats = ["Market chatter"]
    if red: pr = "High"
    elif cats and not noise: pr = "Medium"
    else: pr = "Low"
    if scope == "Sector" and pr == "High": pr = "Medium"
    n, p = len(NEG.findall(title)), len(POS.findall(title))
    sent = "Negative" if n > p else "Positive" if p > n else "Neutral"
    return cats, pr, sent

def gnews(q):
    url = "https://news.google.com/rss/search?q=" + urllib.parse.quote(q) + "&hl=en-IN&gl=IN&ceid=IN:en"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    root = ET.fromstring(urllib.request.urlopen(req, timeout=30).read())
    out = []
    for it in root.iter("item"):
        src = it.find("source")
        source = src.text if src is not None else ""
        title = it.findtext("title", "")
        if source and title.endswith(" - " + source): title = title[: -len(source) - 3]
        try: ts = parsedate_to_datetime(it.findtext("pubDate")).astimezone(timezone.utc).isoformat()
        except Exception: ts = ""
        out.append({"title": title, "link": it.findtext("link", ""), "source": source, "published": ts})
    return out

def main():
    companies = json.load(open("companies.json"))
    now = datetime.now(timezone.utc)
    cutoff = (now - timedelta(days=KEEP_DAYS)).isoformat()
    prev = json.load(open("news.json")).get("items", []) if os.path.exists("news.json") else []
    store = {}
    for it in prev:
        if it["published"] >= cutoff:
            store[it["company"] + "|" + it["key"]] = it
    old_keys = set(store)
    for c in companies:
        names = [c["name"]] + c.get("aliases", [])
        queries = [("Company", "(" + " OR ".join(f'"{n}"' for n in names) + ") when:7d")]
        if c.get("sector"):
            queries.append(("Sector", f'{c["sector"]} India (demand OR prices OR outlook OR regulation OR tariff OR policy) when:7d'))
        for scope, q in queries:
            try: res = gnews(q)
            except Exception as e:
                print("Failed", c["name"], scope, e); continue
            res = res[:25] if scope == "Company" else res[:8]
            for r in res:
                if scope == "Company" and c.get("strict") and not any(n.lower() in r["title"].lower() for n in names):
                    continue
                key = re.sub(r"\W+", "", r["title"].lower())[:80]
                k = c["name"] + "|" + key
                if k in store:
                    store[k].update({"link": r["link"]}); continue
                store[k] = {"company": c["name"], "scope": scope, "key": key, "first_seen": now.isoformat(), **r}
    items, alerts = [], []
    for k, it in store.items():
        it["category"], it["priority"], it["sentiment"] = classify(it["title"], it["scope"])
        if it["scope"] == "Sector" and it["priority"] == "Low": continue
        items.append(it)
        if k not in old_keys and old_keys and it["priority"] == "High" and it["scope"] == "Company":
            alerts.append(f'- **{it["company"]}**: [{it["title"]}]({it["link"]}) ({it["source"]})')
    items.sort(key=lambda x: x["published"], reverse=True)
    json.dump({"updated": now.isoformat(), "companies": [c["name"] for c in companies], "items": items}, open("news.json", "w"), indent=1)
    if alerts: open("alerts.md", "w").write("New high-priority news:\n\n" + "\n".join(alerts))

if __name__ == "__main__":
    main()
