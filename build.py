"""Run from the repository root. Requires Python 3.11+."""
import datetime as dt
import hashlib, json, os, re, subprocess, sys, tempfile
import urllib.request as web
import xml.etree.ElementTree as ET
from html import escape as esc
from pathlib import Path

cfg = json.loads(Path("profile.json").read_text(encoding="utf8"))
user = cfg["login"]
def need(ok, why):
    if not ok:
        raise ValueError(why)

need(re.fullmatch(r"[A-Za-z0-9-]{1,39}", user), "login")
static = Path("assets/generated/static")
dynamic = Path("assets/generated/dynamic")
readme = Path("README.md")
bg, ink, muted = "#181818", "#E8E8E8", "#BFBFBF"

def save(path, data):
    need(not path.is_symlink(), "linked file")
    need(Path.cwd() in path.resolve().parents, "outside root")
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and path.read_bytes() == data:
        return
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        f.write(data)
    os.replace(f.name, path)

def svg(w, h, title, body):
    out = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" '
           f'height="{h}" viewBox="0 0 {w} {h}" role="img">'
           f'<title>{esc(title)}</title>'
           f'<rect width="{w}" height="{h}" fill="{bg}"/>'
           f'{body}</svg>')
    ET.fromstring(out)
    return out.encode()

def text(x, y, value, size=16, color=ink, bold=False):
    weight = 700 if bold else 400
    return (f'<text x="{x}" y="{y}" fill="{color}" '
            f'font-family="monospace" font-weight="{weight}" '
            f'font-size="{size}">{esc(str(value))}</text>')

motion = ('<style>@media (prefers-reduced-motion:reduce){'
          '.reveal{mask:none!important;clip-path:none!important}'
          '}</style>')

def hero():
    p = ET.parse("assets/source/portrait.svg").getroot()
    need(p.get("viewBox") == "0 0 1122 1402", "portrait viewBox")
    colors = [bg, "#505050", "#A0A0A0", ink]
    need(len(p) == 4, "expected four paths")
    paths = ""
    for node, color in zip(p, colors):
        need(node.tag == "{http://www.w3.org/2000/svg}path", "path")
        need(node.get("fill", "").upper() == color, "layer order")
        need(set(node.attrib) <= {"d","fill","fill-rule","id"}, "flatten")
        d = node.attrib["d"]
        need(re.fullmatch(r"[MmZzLlHhVvCcSsQqTtAaEe0-9.,+\s-]+",d),"d")
        if color != bg:
            need(node.get("fill-rule") == "evenodd", "fill rule")
            paths += f'<path d="{d}" fill="{color}" fill-rule="evenodd"/>'
    def series(scale):
        return ";".join(f"{scale*i/64:g}" if i == 0 else
                        str(scale*i/64) for i in range(65))
    def step(attr):
        return (f'<animate attributeName="{attr}" dur="5s" '
                f'calcMode="discrete" values="{series(1402)}" '
                f'keyTimes="{series(1)}" fill="freeze"/>')
    mask = ('<defs><mask id="write" maskUnits="userSpaceOnUse" '
            'x="0" y="0" width="1122" height="1402">'
            '<rect fill="white" width="1122" height="1402">'
            + step("height") + '</rect>'
            '<rect fill="white" y="1402" width="1122" height="21.90625">'
            + step("y") + '<animate attributeName="x" from="1122" '
            'to="0" dur="0.078125s" repeatCount="64" fill="freeze"/>'
            '</rect></mask></defs>')
    art = motion + mask + f'<g class="reveal" mask="url(#write)">{paths}</g>'
    save(static/"portrait-animated.svg", svg(1122,1402,cfg["name"],art))
    panel = motion
    lines = [("name",122,36,.15,1.15),("alias",158,22,1.2,1.8),
             ("focus",212,18,1.85,2.8),("field",240,18,2.85,3.85),
             ("tagline",310,18,3.9,4.85)]
    for i,(key,y,size,start,end) in enumerate(lines):
        label = cfg[key]
        n = len(label)
        need(0 < n and n*size*.62 < 385, "shorten "+key)
        widths = ";".join(str(round(k*size*.602,2)) for k in range(n))
        panel += (f'<clipPath id="c{i}"><rect x="28" y="0" '
                  'width="400" height="400">'
                  f'<set attributeName="width" to="0" dur="{start}s"/>'
                  f'<animate attributeName="width" begin="{start}s" '
                  f'dur="{end-start:.3f}s" calcMode="discrete" '
                  f'values="{widths};400" fill="freeze"/></rect></clipPath>'
                  f'<g class="reveal" clip-path="url(#c{i})">'
                  + text(28,y,label,size,ink if i in (0,4) else muted,i==0)
                  + '</g>')
    panel += '<path d="M28 274H412" stroke="#505050"/>'
    save(static/"identity.svg", svg(440,400,cfg["name"],panel))

class NoRedirect(web.HTTPRedirectHandler):
    def redirect_request(self,*args):
        return None

def query(doc, **args):
    token = os.environ["GITHUB_TOKEN"]
    data = json.dumps(dict(query=doc, variables=args)).encode()
    req = web.Request("https://api.github.com/graphql",data,
        {"Authorization":"Bearer "+token,"Content-Type":"application/json"})
    with web.build_opener(NoRedirect).open(req,timeout=30) as res:
        payload = json.load(res)
    need(not payload.get("errors"), "GraphQL failed or incomplete")
    return payload["data"]["user"]

CAL = """query($u:String!,$a:DateTime!,$b:DateTime!){
 user(login:$u){contributionsCollection(from:$a,to:$b){
 contributionCalendar{weeks{contributionDays{date contributionCount}}}}}}"""
REPOS = """query($u:String!,$p:String){
 user(login:$u){repositories(first:50,after:$p,privacy:PUBLIC,
 ownerAffiliations:[OWNER],isFork:false){
 pageInfo{hasNextPage endCursor}
 nodes{name owner{login} visibility isFork isArchived pushedAt
 primaryLanguage{name} languages(first:100){
 nodes{name} pageInfo{hasNextPage endCursor}}}}}}"""
MORE = """query($u:String!,$r:String!,$p:String){
 user(login:$u){repository(name:$r){visibility languages(first:100,after:$p){
 nodes{name} pageInfo{hasNextPage endCursor}}}}}"""

def pages(first, more):
    seen = set()
    page = first
    while True:
        yield from page["nodes"]
        info = page["pageInfo"]
        if not info["hasNextPage"]:
            return
        cursor = info["endCursor"]
        need(cursor and cursor not in seen,"cursor")
        seen.add(cursor)
        page = more(cursor)

def fetch():
    today = dt.datetime.now(dt.timezone.utc).date()
    dates = [str(today-dt.timedelta(days=i)) for i in range(365,0,-1)]
    data = query(CAL,u=user,a=dates[0]+"T00:00:00Z",
                 b=dates[-1]+"T23:59:59Z")
    cal = data["contributionsCollection"]["contributionCalendar"]
    counts = {}
    for week in cal["weeks"]:
        for day in week["contributionDays"]:
            d, n = day["date"],day["contributionCount"]
            need(d not in counts and type(n) is int and n>=0,"calendar")
            counts[d] = n
    daily = [(d,counts[d]) for d in dates]
    def repos(p):
        return query(REPOS,u=user,p=p)["repositories"]
    seen, langs, recent = set(), {}, []
    for r in pages(repos(None),repos):
        name = r["name"]
        need(r["visibility"]=="PUBLIC" and not r["isFork"],"scope")
        need(r["owner"]["login"].lower()==user.lower(),"owner")
        need(re.fullmatch(r"[A-Za-z0-9_.-]{1,100}",name)
             and name not in (".",".."),"name")
        if name.lower()==user.lower():
            continue
        need(name.lower() not in seen,"duplicate")
        seen.add(name.lower())
        def more(p):
            obj = query(MORE,u=user,r=name,p=p)["repository"]
            need(obj["visibility"]=="PUBLIC","visibility changed")
            return obj["languages"]
        for lang in {l["name"] for l in pages(r["languages"],more)}:
            langs[lang] = langs.get(lang,0)+1
        if not r["isArchived"] and r["pushedAt"]:
            t = dt.datetime.fromisoformat(r["pushedAt"])
            need(t.tzinfo,"timezone")
            lang = (r["primaryLanguage"] or {}).get("name","")
            need(re.fullmatch(r"[\w .+#/-]{0,50}",lang),"language")
            recent.append((t.astimezone(dt.timezone.utc),name,lang))
    recent.sort(key=lambda a:(-a[0].timestamp(),a[1].lower()))
    return daily,len(seen),langs,recent[:3]

def render(daily,total,langs,recent):
    counts = [n for _,n in daily]
    span = daily[0][0]+" to "+daily[-1][0]+" UTC"
    vals = [sum(counts),total,sum(n>0 for n in counts)]
    labels = ["Contributions","Public repos","Active days"]
    print(span, vals, hashlib.sha256(json.dumps(daily).encode()).hexdigest())
    cards = "".join(text(20+i*250,51,x,35,ink,True)
                    +text(20+i*250,84,labels[i],18) for i,x in enumerate(vals))
    stats = svg(760,110,str(vals)+" "+span,cards)
    offset = (dt.date.fromisoformat(daily[0][0]).weekday()+1)%7
    body = text(20,28,span)
    for index,n in enumerate(counts,offset):
        week,row = divmod(index,7)
        band,col = divmod(week,27)
        k = sum(n>=v for v in [1,3,6,10])
        shade = ["#707070","#8C8C8C","#A8A8A8","#C8C8C8",ink][k]
        body += text(25+col*26,60+row*20+band*158,"·:+*#"[k],17,shade)
    body += text(20,368,"Sun to Sat    · 0    : 1-2    + 3-5    * 6-9    # 10+")
    calendar = svg(760,390,"Contributions "+span,body)
    body = text(20,31,"Languages across projects",20)
    order = sorted(langs,key=lambda s:(-langs[s],s.casefold(),s))
    for i,lang in enumerate(order[:8]):
        y = 68+i*32
        w = round(290*langs[lang]/total)
        body += text(20,y,lang[:24])+text(630,y,f"{langs[lang]} / {total}")
        body += f'<rect x="295" y="{y-11}" width="{w}" height="9" fill="{ink}"/>'
    body += text(20,332,"Counts overlap." if order else "No languages reported.")
    rows = []
    for t,name,lang in recent:
        label = name.replace("_",r"\_")
        row = f"- [{label}](https://github.com/{user}/{name})"
        if lang:
            row += " · "+lang.replace("_",r"\_")
        rows.append(row+" · "+str(t.date()))
    block = "\n".join(rows) or "No eligible recently pushed public repositories."
    return {dynamic/"stats.svg":stats, dynamic/"contributions.svg":calendar,
            dynamic/"languages.svg":svg(760,355,"Repository presence",body),
            readme:replace(readme.read_bytes(),block)}

def replace(old, body):
    a,b = [f"<!-- RECENT_DEVELOPMENT:{k} -->".encode() for k in ("START","END")]
    lines = old.splitlines(keepends=True)
    need(old.count(a)==old.count(b)==1,"marker count")
    plain = old.splitlines()
    i,j = plain.index(a),plain.index(b)
    need(i<j and "<" not in body,"invalid block")
    nl = b"\r\n" if lines[i].endswith(b"\r\n") else b"\n"
    mid = nl.join(body.encode().splitlines())+nl
    return b"".join(lines[:i+1])+mid+b"".join(lines[j:])

def git(*args):
    return subprocess.check_output(["git",*args])

def refresh():
    need(not git("status","--porcelain"),"start from clean checkout")
    files = render(*fetch())
    for path,blob in files.items():
        save(path,blob)
    return files

if __name__=="__main__":
    mode = sys.argv[1]
    if mode=="hero":
        hero()
    elif mode=="refresh":
        refresh()
    elif mode=="stage":
        files = refresh()
        names = {p.as_posix():data for p,data in files.items()}
        git("add","--",*names)
        changed = git("diff","--cached","--name-only","-z").split(b"\0")
        need(not git("diff","--name-only"),"unstaged change")
        for raw in filter(None,changed):
            path = raw.decode()
            need(path in names and git("show",":"+path)==names[path],"index")
            need(git("ls-files","-s",path).startswith(b"100644 "),"mode")
            need(git("ls-tree","HEAD",path).startswith(b"100644 "),"baseline")
        git("diff","--cached","--check")
    else:
        raise SystemExit("hero | refresh | stage")
