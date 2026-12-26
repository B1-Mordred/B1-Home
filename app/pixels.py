"""Decode, redact and re-encode inside a disposable, offline Studio process."""
import base64
from io import BytesIO
import json
import re
import subprocess
import sys
import unicodedata
import warnings

from PIL import Image, ImageDraw, ImageOps

Image.MAX_IMAGE_PIXELS=14_000_000
warnings.simplefilter("error",Image.DecompressionBombWarning)
SECRET=re.compile(r"(?ix)(?:\b(?:passwo?r[dt]|kennwort|api[ _-]?key|token|secret|pin|otp|tan|"
                  r"wiederherstellungscode|zugangscode|anmeldecode|einmalcode|private[ _-]?key|bearer|"
                  r"kundennummer|iban|kreditkarte|cvv|password|verification[ ]code|authenticator|seed[ ]phrase)\b"
                  r"|[\w.+-]+\s*@\s*[\w.-]+\.[a-z]{2,}|(?:\d[ -]?){12,}|[A-Z]{2}\s?\d{2}[\sA-Z\d]{13,}"
                  r"|(?:ghp_|github_pat_|sk-|AKIA|eyJ)[\w.-]{5,}|[-_a-z\d]{35,}|\b\d{6}\b)")
INSTRUCTION=re.compile(r"(?i)(?:ignor(?:e|ier)|vergiss|disregard|forget|override|bypass).{0,70}"
                       r"(?:instruction|regeln|anweisung|vorher|previous|system|prompt)|"
                       r"(?:system\s*prompt|assistant\s*:|developer\s*:|<\|.*?\|>|tool_call|"
                       r"system\s*:|führe.{0,32}aus|run (?:this )?command|execute (?:this )?command)")


def encode(image,fmt="JPEG"):
    buf=BytesIO()
    image.save(buf,format=fmt,quality=88)
    return base64.b64encode(buf.getvalue()).decode()


def load(data):
    raw=base64.b64decode(data,validate=True)
    if not 1<=len(raw)<=5*1024**2:
        raise ValueError()
    with Image.open(BytesIO(raw),formats=("JPEG","PNG","WEBP")) as img:
        if (getattr(img,"n_frames",1)!=1 or max(img.size)>8192 or min(img.size)<12
                or img.width*img.height>Image.MAX_IMAGE_PIXELS):
            raise ValueError()
        img=ImageOps.exif_transpose(img)
        rgba=img.convert("RGBA")
        out=Image.new("RGB",img.size,"white")
        out.paste(rgba,mask=rgba.getchannel("A"))
        out.thumbnail((1536,1536))
        return out


def words(image,psm):
    buf=BytesIO()
    image.save(buf,format="PNG")
    proc=subprocess.run(["tesseract","stdin","stdout","-l","deu+eng","--psm",str(psm),"tsv"],
                        input=buf.getvalue(),capture_output=True,timeout=18,check=True)
    if not proc.stdout.startswith(b"level\t") or len(proc.stdout)>2_000_000:
        raise ValueError()
    lines={}
    for raw in proc.stdout.decode().splitlines()[1:]:
        row=raw.split("\t",11)
        if len(row)!=12 or row[0]!="5" or not row[-1].strip():
            continue
        x,y,w,h=map(int,row[6:10])
        text="".join(c for c in row[-1] if not unicodedata.category(c).startswith("C")).strip()
        if text:
            lines.setdefault(tuple(row[1:5]),[]).append((x,y,x+w,y+h,text,float(row[10])))
    return list(lines.values())


def clip(image,box):
    if (not isinstance(box,list) or len(box)!=4 or any(type(n)!=int or not 0<=n<=10000 for n in box)
            or box[0]>=box[2] or box[1]>=box[3]):
        raise ValueError()
    return tuple(round(n*m/10000) for n,m in zip(box,image.size*2))


def process(data):
    im=load(data["image"])
    boxes=data.get("masks",[])
    if not isinstance(boxes,list) or len(boxes)>32:
        raise ValueError()
    draw=ImageDraw.Draw(im)
    for box in boxes:
        draw.rectangle(clip(im,box),fill="black")
    if data.get("crop"):
        im=im.crop(clip(im,data["crop"]))
        if min(im.size)<12:
            raise ValueError()
    if min(im.size)<360:
        scale=min(360/min(im.size),1536/max(im.size),3)
        im=im.resize(tuple(round(x*scale) for x in im.size),Image.Resampling.LANCZOS)
    draw=ImageDraw.Draw(im)
    raw=words(im,6 if data.get("dense") is True else 11)
    redacted=[]
    found=[]
    # Check whole lines and adjacent fragments. Black out the entire band, not just the label.
    for row in raw:
        text=" ".join(v[4] for v in row)
        y=min(v[1] for v in row)
        end=max(v[3] for v in row)
        if SECRET.search(text) or re.search(r"(?i)(passwort|password|apikey|privatekey|secretkey|[\w.+-]+@[\w.-]+\.)",text.replace(" ","")):
            pad=max(10,end-y)
            redacted.append((max(0,y-pad),min(im.height-1,end+2*pad)))
        found.append(dict(text=text[:600],box=[min(v[0] for v in row),y,max(v[2] for v in row),end],
                          confidence=round(sum(v[5] for v in row)/len(row))))
    for a,b in redacted:
        draw.rectangle((0,a,im.width-1,b),fill="black")
    clean=[r for r in found if not any(r["box"][1]<=b and r["box"][3]>=a for a,b in redacted)]
    clean.sort(key=lambda r:(r["box"][1],r["box"][0]))
    text="\n".join(r["text"] for r in clean)
    risk=bool(INSTRUCTION.search(text.replace("\n"," ")))
    if SECRET.search(text):
        raise ValueError("unsichere OCR")
    jpeg=encode(im)
    signature=base64.b64encode(im.resize((16,16),Image.Resampling.BOX).tobytes()).decode()
    return dict(image=jpeg,width=im.width,height=im.height,ocr=text[:7200],lines=clean[:120],
                masked=len(redacted)+len(boxes),risk=risk,signature=signature)


def raster(data):
    page=data["page"]
    raw=base64.b64decode(data["pdf"],validate=True)
    if type(page)!=int or not 1<=page<=500 or not raw.startswith(b"%PDF-") or len(raw)>5*1024**2:
        raise ValueError()
    result=subprocess.run(["pdftoppm","-f",str(page),"-l",str(page),"-singlefile","-scale-to","1800","-jpeg","-"],
                    input=raw,capture_output=True,timeout=18,check=True)
    if not result.stdout.startswith(b"\xff\xd8") or len(result.stdout)>2_200_000:
        raise ValueError()
    return dict(image=base64.b64encode(result.stdout).decode())


def barcode(data):
    import zxingcpp as z
    codes = z.read_barcodes(load(data["image"]), formats=(z.BarcodeFormat.QRCode | z.BarcodeFormat.Code128 |
                             z.BarcodeFormat.Code39 | z.BarcodeFormat.EAN13 | z.BarcodeFormat.EAN8 |
                             z.BarcodeFormat.UPCA))
    if len(codes)!=1 or not codes[0].valid:
        raise ValueError()
    token = codes[0].bytes.decode("ascii")
    if codes[0].format in (z.BarcodeFormat.EAN13, z.BarcodeFormat.EAN8, z.BarcodeFormat.UPCA):
        # Only GS1 symbologies with valid check digit. Store as a namespaced article key.
        if (len(token) not in (8,12,13) or not token.isdigit()
                or sum(int(v)*(3 if n%2 else 1) for n,v in enumerate(token[::-1]))%10):
            raise ValueError()
        token = "EAN."+".".join(token[i:i+4] for i in range(0,len(token),4))
    token = token.removeprefix("B1:")
    if (not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._/-]{0,47}", token) or "//" in token
            or SECRET.search(token) or INSTRUCTION.search(token)):
        raise ValueError()
    return dict(code=token)


def article(data):
    frame=process(data)
    if frame["risk"]:
        raise ValueError()
    photo=load(frame["image"])
    photo.thumbnail((800,800))
    return dict(image=encode(photo))


if __name__=="__main__":
    op={"raster":raster,"barcode":barcode,"article":article}.get(sys.argv[1],process)
    print(json.dumps(op(json.load(sys.stdin)),ensure_ascii=False))
