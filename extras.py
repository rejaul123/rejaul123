"""Optional compact diagrams and badges. Run once from the root."""
import build as b
import json, re
from pathlib import Path

def diagram(name, title, steps, animated=False):
    body = ('<style>@media (prefers-reduced-motion:reduce)'
            '{g{opacity:1!important}}</style>')
    for i,(label,detail) in enumerate(steps):
        y = 20+70*i
        box = f'<rect x="14" y="{y}" width="332" height="57" fill="#252525"/>'
        if i:
            box += f'<path d="M180 {y-12}v12" stroke="#888"/>'
        box += b.text(24,y+23,label,16,b.ink,True)
        box += b.text(24,y+43,detail,13,b.muted)
        if animated:
            box += (f'<animate attributeName="opacity" values="0;0;1;1" '
                    f'keyTimes="0;{.02+i*.18:.2f};{.16+i*.18:.2f};1" '
                    'dur="1.8s" fill="freeze"/>')
        body += "<g>"+box+"</g>"
    if animated:
        body += '<path d="M346 328h9V48h-9l5 -4m-5 4l5 4" fill="none" stroke="#aaa"/>'
    b.save(b.static/name,b.svg(362,378,title,body))

diagram("engineering-philosophy.svg","Engineering philosophy",[
    ("Problem","Define the goal and constraints."),
    ("System","Map inputs, boundaries and outputs."),
    ("Architecture","Choose interfaces and trade-offs."),
    ("Implementation","Build and integrate the parts."),
    ("Evaluation","Test assumptions. Revisit the goal.")],True)
diagram("profile-architecture.svg","Profile architecture",[
    ("Actions","Start a scheduled or manual run."),
    ("GraphQL","Fetch public data and daily counts."),
    ("Python","Validate and aggregate the data."),
    ("Renderer","Draw SVGs and write the recent list."),
    ("Git","Publish only approved changes.")])

icons = Path("icons.json")
paths = json.loads(icons.read_text("utf8")) if icons.exists() else {}
labels = ["C","Python","JavaScript","Kotlin","React","Android",
          "Photoshop","After Effects","Illustrator"]
for i,label in enumerate(labels,1):
    d = paths.get(label)
    icon = ""
    if d:
        b.need(re.fullmatch(r"[MmZzLlHhVvCcSsQqTtAaEe0-9.,+\s-]+",d),"path")
        icon = f'<path fill="{b.ink}" transform="translate(9 8) scale(.75)" d="{d}"/>'
    x = 35 if icon else 10
    w = x+10+9*len(label)
    badge = f'<rect x=".5" y=".5" width="{w-1}" height="33" rx="5" '
    badge += 'stroke="#505050" fill="none"/>'
    body = badge+icon+b.text(x,22,label,13)
    b.save(b.static/f"badges/{i:02}.svg",b.svg(w,34,label,body))
    print(f'![{label}](assets/generated/static/badges/{i:02}.svg)')
