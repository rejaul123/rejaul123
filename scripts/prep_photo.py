"""
Prepare a portrait photo for clean ASCII conversion:
  1. remove the background (rembg) so the subject is isolated
  2. boost LOCAL contrast (CLAHE) so a flatly-lit face gains highlights and
     shadows -- this is what turns a dark blob into a recognizable face
  3. composite the subject onto pure white so the background reads as blank
     (white -> spaces in the ascii ramp)

Output: source-prepped.png (grayscale), consumed by make_ascii_svg.py.
Run once whenever the source photo changes; the ascii SVG itself is static.

    python scripts/prep_photo.py <input.jpg> [output.png]
"""
import os
import sys

import cv2
import numpy as np
from PIL import Image
from rembg import remove

HERE = os.path.dirname(os.path.abspath(__file__))
INP = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "..", "source-photo.jpg")
OUT = sys.argv[2] if len(sys.argv) > 2 else os.path.join(HERE, "..", "source-prepped.png")

# 1. cut out the subject
cut = remove(Image.open(INP).convert("RGBA"))
rgb = np.array(cut.convert("RGB"))
alpha = np.array(cut.split()[-1])                 # 0 = background


# Background removal can cut into the right side of this evenly lit headshot.
# Refine the mask using the plain grey studio background connected to the edges.
studio = rgb.astype(np.float32)
studio_bg = np.median(studio[:max(1,rgb.shape[0]//30)].reshape(-1,3), axis=0)
studio_dist = np.linalg.norm(studio - studio_bg, axis=2)
studio_chroma = studio.max(axis=2) - studio.min(axis=2)
candidate = ((studio_dist < 48) & (studio_chroma < 24)).astype(np.uint8)
count, labels = cv2.connectedComponents(candidate, connectivity=8)
border_labels = np.unique(np.concatenate([labels[0], labels[:, 0], labels[:, -1]]))
border_labels = border_labels[border_labels != 0]
background = np.isin(labels, border_labels)
subject = (~background).astype(np.uint8)
cs, _ = cv2.findContours(subject, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
subject[:] = 0
if cs:
    cv2.drawContours(subject, [max(cs, key=cv2.contourArea)], -1, 1, thickness=cv2.FILLED)
refined = (subject * 255).astype(np.uint8)

# Use the studio-based mask for the head and shoulders, retaining rembg's soft
# hair strands along the top of the hair.
mh, mw = alpha.shape
my = np.linspace(0, 1, mh)[:, None]
alpha = np.where(my < .20, np.maximum(alpha, refined), refined).astype(np.uint8)
rgb = np.array(Image.open(INP).convert("RGB"))

# 2. local-contrast the luminance (CLAHE)
gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
clahe = cv2.createCLAHE(clipLimit=2.6, tileGridSize=(8, 8))
gray = clahe.apply(gray)

# a touch of global lift so the face sits in the sparse end of the ramp
gray = cv2.convertScaleAbs(gray, alpha=1.05, beta=18)


# Give all warm skin a single even tone while retaining dark facial features.
# This avoids CLAHE turning normal skin shading into blotchy ASCII patches.
rgb_f = rgb.astype(np.float32)
red, green, blue = rgb_f[..., 0], rgb_f[..., 1], rgb_f[..., 2]
h, w = gray.shape
yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
xx /= w
yy /= h
natural = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY).astype(np.float32)
smooth_l = cv2.GaussianBlur(natural, (0, 0), max(0.6, w / 1200))
warm = (red - blue > 28) & (red > green + 10) & (red > 65)
region = (alpha > 127) & (xx > .29) & (xx < .75) & (yy > .16) & (yy < .89)

# Include facial features enclosed by skin so their surroundings stay clean.
skin_seed = (warm & region & (smooth_l > 105)).astype(np.uint8)
kernel = max(3, int(w * .025)) | 1
face_area = cv2.morphologyEx(skin_seed, cv2.MORPH_CLOSE,
                            cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (kernel, kernel)))
face_area = cv2.morphologyEx(face_area, cv2.MORPH_OPEN,
                            cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3)))

# Fill interior holes in the face area (eyes, lips and glasses).
contours, _ = cv2.findContours(face_area, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
filled = np.zeros_like(face_area)
if contours:
    largest = max(contours, key=cv2.contourArea)
    cv2.drawContours(filled, [largest], -1, 1, thickness=cv2.FILLED)
face_area = (filled > 0) & region

flat = gray.astype(np.float32).copy()
# Uniform light skin -> blank ASCII, matching the clean face in this style.
tone = np.full_like(flat, 255.0)
tone[smooth_l < 132] = 145
tone[smooth_l < 108] = 105
tone[smooth_l < 78]  = 65
tone[smooth_l < 48]  = 35

# Draw glasses from the neutral grey frame, without dark patches under the eyes.
glasses = (xx > .345) & (xx < .725) & (yy > .342) & (yy < .468)
neutral = (red - blue) / np.maximum(smooth_l, 1) < .40
frame = glasses & neutral & (smooth_l < 158) & (smooth_l > 25)
tone[frame] = 85

# Keep lenses clean except for eyes and the frame.
eyes = ((((xx-.467)/.040)**2 + ((yy-.388)/.018)**2) < 1) |        ((((xx-.626)/.044)**2 + ((yy-.390)/.018)**2) < 1)
inside_lens = glasses & ~frame & ~eyes & (smooth_l >= 112)
tone[inside_lens] = 255
tone[eyes & (smooth_l < 115)] = 65
tone[eyes & (smooth_l < 72)] = 20
tone[eyes & (smooth_l >= 115)] = 245

# Nose and lips: retain only distinct dark lines.
nose = (xx > .478) & (xx < .604) & (yy > .405) & (yy < .496)
tone[nose] = 255
detail = cv2.GaussianBlur(natural, (0, 0), w / 120) - smooth_l
tone[nose & (yy > .462) & (detail > 23)] = 135
lips = (xx > .48) & (xx < .605) & (yy > .515) & (yy < .558)
tone[lips & (smooth_l < 128)] = 125

flat[face_area] = tone[face_area]

# Remove small marks on the white shirt and make the blazer a calmer tone.
shirt = (alpha > 127) & (yy > .575) & (xx > .35) & (xx < .68) &         ~face_area & (np.abs(red-blue) < 25) & (natural > 125)
flat[shirt] = 255
blazer = (alpha > 127) & (yy > .575) & (blue-red > 8) & ~face_area
flat[blazer] = np.clip(flat[blazer] * .25 + 105, 105, 135)

# Normalize coordinates so the same preparation works on the supplied headshot.
from PIL import ImageDraw
N = w
canvas_size = (w, h)
_before = flat.copy()


# Hand-fitted contours follow the features in the supplied photograph.
canvas_im=Image.new("L",canvas_size,3)
pen=ImageDraw.Draw(canvas_im)

def bez(start,*segments,steps=24):
    pts=[start]
    p0=start
    for seg in segments:
        if len(seg)==2:
            pts.append(seg);p0=seg
        else:
            p1,p2,p3=seg
            for j in range(1,steps+1):
                t=j/steps;u=1-t
                pts.append(tuple(u**3*p0[k]+3*u*u*t*p1[k]+3*u*t*t*p2[k]+t**3*p3[k] for k in range(2)))
            p0=p3
    return pts

def P(pts):
    return [(x*w/1000,y*h/1000) for x,y in pts]

def shape(start,*segments,fill=1):
    pen.polygon(P(bez(start,*segments)),fill=fill)

def stroke(start,*segments,fill=1,width=3):
    pts=P(bez(start,*segments))
    w=max(1,round(width*N/1000))
    pen.line(pts,fill=fill,width=w,joint="curve")
    for x,y in (pts[0],pts[-1]):
        pen.ellipse((x-w/2,y-w/2,x+w/2,y+w/2),fill=fill)

def oval(cx,cy,rx,ry,fill):
    pen.ellipse(P([(cx-rx,cy-ry),(cx+rx,cy+ry)]),fill=fill)

# Eyebrows
shape((397,340),((407,326),(426,318),(449,320)),((474,322),(499,333),(519,347)),
      ((498,341),(477,333),(451,331)),((429,330),(412,334),(397,340)),fill=0)
shape((557,352),((577,335),(601,326),(628,327)),((654,327),(674,339),(685,353)),
      ((666,343),(648,337),(627,337)),((603,337),(580,344),(557,352)),fill=0)

# Temple pieces behind the lenses
stroke((353,373),((354,363),(363,358),(383,354)),fill=1,width=8)
stroke((699,369),((710,369),(717,370),(718,376)),((717,383),(708,385),(697,386)),fill=1,width=8)

# Glasses rims, traced to the actual lens outlines.
shape((383,354),
 ((404,347),(473,347),(502,356)),
 ((521,361),(528,369),(528,381)),
 ((525,407),(513,438),(497,449)),
 ((481,460),(433,461),(414,452)),
 ((399,444),(391,421),(386,398)),
 ((382,382),(378,363),(383,354)),fill=1)
shape((395,366),
 ((416,359),(475,359),(501,368)),
 ((515,373),(517,380),(514,394)),
 ((509,417),(500,438),(486,444)),
 ((469,451),(434,451),(419,443)),
 ((407,435),(401,414),(396,392)),
 ((393,378),(391,370),(395,366)),fill=3)

shape((566,370),
 ((583,359),(646,355),(681,360)),
 ((695,362),(700,366),(699,380)),
 ((697,410),(688,441),(674,452)),
 ((659,464),(612,465),(594,456)),
 ((579,448),(570,423),(562,397)),
 ((558,383),(558,376),(566,370)),fill=1)
shape((576,377),
 ((591,368),(646,366),(679,371)),
 ((689,373),(689,380),(687,395)),
 ((684,418),(677,440),(665,447)),
 ((650,455),(615,455),(601,448)),
 ((588,441),(580,418),(573,396)),
 ((569,385),(570,381),(576,377)),fill=3)
stroke((526,376),((538,371),(550,372),(562,377)),fill=1,width=8)

# Eyes: almond shapes, dark upper lids, irises and pupils.
for cx,cy in [(469,388),(626,390)]:
    eye=bez((cx-35,cy+1),
      ((cx-22,cy-13),(cx-9,cy-17),(cx+3,cy-16)),
      ((cx+17,cy-15),(cx+29,cy-7),(cx+36,cy)),
      ((cx+22,cy+12),(cx-16,cy+14),(cx-35,cy+1)))
    em=Image.new("L",canvas_size,0)
    ImageDraw.Draw(em).polygon(P(eye),fill=255)
    inner=Image.new("L",canvas_size,2)
    ep=ImageDraw.Draw(inner)
    ep.ellipse(P([(cx-14,cy-16),(cx+14,cy+15)]),fill=0)
    ep.ellipse(P([(cx+2,cy-7),(cx+6,cy-3)]),fill=3)
    canvas_im.paste(inner,(0,0),em)
    stroke((cx-36,cy+1),((cx-22,cy-13),(cx-9,cy-18),(cx+3,cy-17)),
           ((cx+18,cy-16),(cx+30,cy-7),(cx+37,cy)),fill=0,width=3.6)
    stroke((cx-31,cy+4),((cx-14,cy+14),(cx+18,cy+13),(cx+33,cy+2)),fill=1,width=2)
    stroke((cx-25,cy-17),((cx-10,cy-26),(cx+15,cy-25),(cx+30,cy-15)),fill=2,width=2.5)

# Nose bridge, wings and nostrils
stroke((578,397),((582,421),(586,446),(591,460)),((600,475),(595,487),(581,489)),fill=2,width=3)
stroke((497,465),((484,472),(482,483),(493,487)),fill=2,width=3)
stroke((493,485),((500,479),(508,480),(515,487)),((510,492),(500,491),(493,485)),fill=1,width=3.5)
stroke((566,486),((574,478),(582,478),(587,484)),((582,490),(573,491),(566,486)),fill=1,width=3.5)
stroke((523,491),((535,496),(550,496),(559,491)),fill=2,width=2.5)

# Moustache
shape((451,535),
 ((459,516),(475,503),(496,498)),
 ((516,492),(532,492),(543,497)),
 ((555,490),(572,492),(588,499)),
 ((607,508),(619,521),(622,535)),
 ((608,532),(591,523),(574,520)),
 ((559,516),(549,515),(542,516)),
 ((528,516),(512,520),(497,524)),
 ((479,529),(464,537),(451,535)),fill=0)

# Lips and mouth
shape((481,531),
 ((501,520),(522,515),(535,518)),
 ((541,520),(545,520),(550,517)),
 ((565,516),(588,524),(603,530)),
 ((586,541),(567,554),(549,556)),
 ((528,558),(502,545),(481,531)),fill=2)
stroke((482,530),((503,528),(521,525),(542,527)),((565,526),(584,527),(603,529)),fill=0,width=3)
stroke((492,534),((517,532),(565,532),(592,532)),((574,539),(513,540),(492,534)),fill=1,width=2)
stroke((528,575),((539,565),(550,565),(563,568)),((554,576),(545,582),(538,583)),fill=1,width=5)

# Beard along the jaw and sideburns
shape((357,383),
 (367,382),
 ((367,426),(370,467),(380,503)),
 ((393,550),(418,590),(455,615)),
 ((485,636),(516,648),(544,648)),
 ((577,648),(609,631),(635,607)),
 ((665,580),(683,544),(691,505)),
 ((697,474),(700,442),(704,420)),
 (709,422),
 ((706,469),(698,514),(686,545)),
 ((670,587),(640,622),(605,644)),
 ((580,660),(558,668),(537,666)),
 ((508,664),(478,650),(449,630)),
 ((412,603),(386,567),(372,529)),
 ((359,491),(352,434),(357,383)),fill=1)
shape((385,568),
 ((410,601),(447,633),(484,648)),
 ((519,662),(555,663),(585,649)),
 ((616,635),(644,610),(665,582)),
 ((650,607),(627,630),(601,645)),
 ((574,661),(551,667),(526,663)),
 ((483,657),(438,630),(408,599)),
 ((399,589),(391,578),(385,568)),fill=0)

# Ears
stroke((337,385),((331,397),(335,424),(342,440)),((346,448),(350,448),(354,443)),fill=2,width=3)
stroke((347,397),((341,404),(343,419),(350,426)),fill=2,width=2.5)
stroke((711,391),((709,407),(706,423),(701,433)),fill=2,width=2.5)


# Clear the face with a polygon fitted to the hairline and jaw.
# Keep the natural hair above it.
boundary=bez((344,370),
 ((342,300),(355,248),(407,218)),
 ((444,181),(535,174),(596,198)),
 ((655,207),(680,242),(690,302)),
 ((699,336),(714,365),(712,397)),
 ((707,458),(694,515),(666,565)),
 ((635,617),(589,667),(535,668)),
 ((478,668),(422,625),(393,578)),
 ((365,530),(352,454),(344,370)))
clear=Image.new("L",canvas_size,0)
cp=ImageDraw.Draw(clear)
cp.polygon(P(boundary),fill=255)
clear_a=np.asarray(clear)>0

flat=np.where(clear_a,255.0,flat)
flat[face_area]=255.0

# Natural hair: preserve the photographed hair texture.
natural_prep=cv2.convertScaleAbs(clahe.apply(cv2.cvtColor(rgb,cv2.COLOR_RGB2GRAY)),alpha=1.05,beta=18).astype(np.float32)
hair=(alpha>80)&(yy<.40)&~clear_a&~face_area
flat[hair]=natural_prep[hair]

# The forehead boundary above may overlap the lower hairline.
# Restore dark, neutral hair pixels at the edge.
dark_hair=(alpha>80)&(yy<.37)&(natural<76)&(red-blue<32)
hairline=dark_hair & ((yy<.30) | (xx<.395) | (xx>.685))
flat[hairline]=natural_prep[hairline]

# Draw the photographed facial features, thickened slightly so that thin
# glasses and eyebrows survive the 100 x 53 ASCII sampling.
# Fill the beard along the photographed jaw with an even, continuous tone.
outer=bez((356,420),(365,421),
 ((369,467),(373,505),(386,538)),
 ((407,588),(463,646),(533,649)),
 ((598,647),(651,595),(678,540)),
 ((692,502),(700,459),(703,420)),(710,421),
 ((705,484),(691,544),(666,578)),
 ((630,635),(584,670),(536,671)),
 ((481,670),(423,628),(391,578)),
 ((366,536),(357,474),(356,420)))
pen.polygon(P(outer),fill=0)

# Thicker, simpler nose and ear outlines for the low-resolution ASCII grid.
stroke((580,414),((582,435),(586,452),(589,463)),((598,477),(596,486),(584,489)),fill=1,width=5)
stroke((336,377),((326,388),(330,420),(337,438)),((344,449),(350,448),(353,440)),fill=1,width=5)

feat=np.asarray(canvas_im)
palette=np.array([0,20,95,255],dtype=np.float32)
drawn=palette[feat]
k=max(1,round(w/800))
kernel2=cv2.getStructuringElement(cv2.MORPH_ELLIPSE,(2*k+1,2*k+1))
drawn=cv2.erode(drawn,kernel2)
flat=np.minimum(flat,drawn)

# Define the sides of the neck beneath the chin with a light outline.
neck=Image.new("L",canvas_size,255)
npn=ImageDraw.Draw(neck)
for pts in [
 bez((383,582),((382,615),(404,657),(451,744))),
 bez((643,596),((641,641),(616,700),(595,749))),
]:
 npn.line(P(pts),fill=145,width=max(2,round(w*.009)))
flat=np.minimum(flat,np.asarray(neck).astype(np.float32))

gray=np.clip(flat,0,255).astype(np.uint8)

# 3. paste onto white using the alpha mask (feathered a hair to avoid a halo)
mask=(alpha.astype(np.float32)/255.0)
mask=cv2.GaussianBlur(mask,(0,0),1.0)
out=gray.astype(np.float32)*mask+255.0*(1.0-mask)
out=np.clip(out,0,255).astype(np.uint8)

# Enlarge the head and leave a small gap above the terminal footer.
image = Image.fromarray(out, mode="L")
# Square crop retaining proportions; crop more from the lower body.
image = image.crop((round(.125*w), round(.035*h), round(.925*w), round(.835*h)))
canvas = Image.new("L", image.size, 255)
scale = .97
small = image.resize((round(image.width*scale), round(image.height*scale)), Image.Resampling.LANCZOS)
canvas.paste(small, ((image.width-small.width)//2, 0))
canvas.save(OUT)
print("wrote", OUT, canvas.size)
