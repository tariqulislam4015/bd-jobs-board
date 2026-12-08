"""প্রতিদিন চলে: সোর্স পেজ ফেচ -> Claude দিয়ে সার্কুলার নিষ্কাশন -> jobs.json মার্জ।"""
import os, json, re, hashlib, time, datetime as dt
from urllib.parse import urljoin
import requests
from bs4 import BeautifulSoup

SOURCES = [
    "https://jobsnoticebd.com/",
    "https://bdgovt.info/category/govt-job/",
    "https://www.ajkerpatrika.com/job/bank",
    "https://www.jugantor.com/job-seek",
]
MODEL = os.environ.get("CLAUDE_MODEL", "claude-sonnet-5-5")
KEY = os.environ["ANTHROPIC_API_KEY"]
TODAY = dt.date.today()
UA = {"User-Agent": "Mozilla/5.0 (bd-jobs-board personal project)"}

PROMPT = """নিচে একটি বাংলাদেশি চাকরির নিউজ/লিস্টিং পেজের টেক্সট ও লিংক আছে। আজ {today}।
শুধু যেসব সার্কুলারের আবেদনের শেষ তারিখ আজ বা ভবিষ্যতে, সেগুলো JSON array হিসেবে দাও (অন্য কিছু লিখো না)।
প্রতিটি অবজেক্ট: {{"t":পদ/শিরোনাম,"o":প্রতিষ্ঠান,"c":"govt|bank|private|ngo|edu|def","p":বেতন (না থাকলে "বিজ্ঞপ্তি দেখুন"),"pn":বেতনের সর্বনিম্ন সংখ্যা (না জানলে 0),"s":"YYYY-MM-DD বা ''","d":"YYYY-MM-DD","l":পেজে থাকা সরাসরি লিংক,"r":যোগ্যতা/শর্ত সংক্ষেপে}}
নিয়ম: পেজে যা লেখা নেই তা অনুমান করবে না। লিংক শুধু দেওয়া লিংক তালিকা থেকে নেবে।

{page}"""

def fetch(url):
    r = requests.get(url, headers=UA, timeout=30); r.raise_for_status()
    s = BeautifulSoup(r.text, "html.parser")
    for t in s(["script", "style", "nav", "footer"]): t.decompose()
    links = [f"{a.get_text(' ', strip=True)} -> {urljoin(url, a['href'])}"
             for a in s.find_all("a", href=True) if len(a.get_text(strip=True)) > 15]
    text = re.sub(r"\s+", " ", s.get_text(" ", strip=True))[:12000]
    return "পেজ টেক্সট:\n" + text + "\n\nলিংক:\n" + "\n".join(links[:150])

def ask(page):
    r = requests.post("https://api.anthropic.com/v1/messages", timeout=120,
        headers={"x-api-key": KEY, "anthropic-version": "2023-06-01", "content-type": "application/json"},
        json={"model": MODEL, "max_tokens": 4000,
              "messages": [{"role": "user", "content": PROMPT.format(today=TODAY, page=page)}]})
    r.raise_for_status()
    txt = "".join(b.get("text", "") for b in r.json()["content"])
    m = re.search(r"\[.*\]", txt, re.S)
    return json.loads(m.group(0)) if m else []

def key(j):
    return hashlib.sha1(f"{j['t']}|{j['o']}|{j['d']}".encode()).hexdigest()[:12]

def valid(j):
    try:
        return j["c"] in {"govt","bank","private","ngo","edu","def"} and dt.date.fromisoformat(j["d"]) >= TODAY and j["t"] and j["o"]
    except Exception:
        return False

old = {}
try:
    for j in json.load(open("jobs.json", encoding="utf8"))["jobs"]: old[j["id"]] = j
except Exception: pass
# পুরোনো/মেয়াদোত্তীর্ণ বাদ (তারিখ ছাড়া কার্ড ১৫ দিন রাখা হয়)
now = int(time.time() * 1000)
jobs = {k: j for k, j in old.items()
        if (j.get("d") and j["d"] >= str(TODAY)) or (not j.get("d") and now - j.get("n", 0) < 15 * 864e5)}
for url in SOURCES:
    try:
        for j in ask(fetch(url)):
            if not valid(j): continue
            j["id"] = key(j)
            j.setdefault("pn", 0); j.setdefault("s", ""); j.setdefault("r", ""); j.setdefault("p", "বিজ্ঞপ্তি দেখুন")
            j["n"] = jobs.get(j["id"], {}).get("n", now)
            jobs[j["id"]] = {**jobs.get(j["id"], {}), **j}
        print("ok", url)
    except Exception as e:
        print("skip", url, e)   # একটি সোর্স ফেল করলেও বাকিগুলো চলবে
# হাতে লেখা এন্ট্রি (জব ম্যানুয়ালি যোগ করতে চাইলে) jobs-manual.json এ রাখুন
try:
    for j in json.load(open("jobs-manual.json", encoding="utf8")): jobs[j["id"]] = j
except Exception: pass
out = sorted(jobs.values(), key=lambda j: j.get("d") or "9999")
json.dump({"updated": dt.datetime.utcnow().isoformat() + "Z", "jobs": out},
          open("jobs.json", "w", encoding="utf8"), ensure_ascii=False, indent=1)
print(len(out), "jobs")
