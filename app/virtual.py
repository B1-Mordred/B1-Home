"""Disposable graphical applications for an isolated X display. No host window handles."""
import base64
import json
from pathlib import Path
import subprocess
import sys
import time
import tkinter as tk

def run(job,root):
    desk=tk.Tk()
    desk.geometry("1024x688+0+0")
    desk.configure(bg="#101c2c")
    desk.overrideredirect(True)
    tk.Label(desk,text="B1    /    Eigener Desktop     •     Lokal und ohne Netzwerk",
             bg="#101c2c",fg="#72ead1",font=("DejaVu Sans",13,"bold")).pack(anchor="w",padx=20,pady=10)
    windows={}
    transfers={}
    fields={}
    def focus(name):
        windows[name].lift()
        fields[name].focus_force()
    for name,title,x,y in (("editor","Projekttext",16,50),("notes","Notizen",532,100)):
        win=tk.Toplevel(desk,bg="#385673")
        win.geometry(f"474x494+{x}+{y}")
        win.overrideredirect(True)
        windows[name]=win
        tk.Label(win,text=title,bg="#385673",fg="white",font=("DejaVu Sans",12,"bold")).pack(anchor="w",padx=10,pady=8)
        entry=tk.Text(win,wrap="word",undo=True,font=("DejaVu Sans",12),padx=12,pady=12,
                      bg="#edf5fb",fg="#132437",insertbackground="#096060",width=10,height=5)
        entry.insert("1.0",job.get(name,""))
        entry.mark_set("insert","end-1c")
        fields[name]=entry
        entry.bind("<Button-1>",lambda e,n=name: focus(n))
        def copy(a=name,b="notes" if name=="editor" else "editor"):
            fields[b].insert("end",fields[a].get("1.0","end-1c")[:24000])
            focus(b)
        bar=tk.Frame(win,bg="#385673")
        bar.pack(side="bottom",fill="x",padx=6,pady=4)
        transfers[name]=tk.Button(bar,text="Ins andere Fenster kopieren",command=copy)
        transfers[name].pack(side="left")
        tk.Button(bar,text="Alles markieren",command=lambda f=entry:f.tag_add("sel","1.0","end-1c")).pack(side="right")
        entry.pack(fill="both",expand=True,padx=3)
    desk.update()
    # Xvfb has no window manager to raise the second window above the background.
    windows["notes"].lift()
    focus("editor")
    desk.update()
    def x(*args):
        subprocess.run(["xdotool",*map(str,args)],timeout=6,check=True)
    for step in job["events"]:
        op=step["op"]
        if op in ("focus","window"):
            target=step["window"]
            if op=="window":
                windows[target].geometry("{w}x{h}+{x}+{y}".format(**step))
            focus(target)
        if op=="transfer":
            transfers[step["window"]].invoke()
        if op=="click":
            x("mousemove",step["x"],step["y"],"click",1)
        if op=="drag":
            x("mousemove",step["x"],step["y"],"mousedown",1,"mousemove",step["toX"],step["toY"],"mouseup",1)
        if op=="scroll":
            x("click",4 if step["up"] else 5)
        if op=="key":
            x("key","--clearmodifiers",step["key"])
        if op=="type":
            # Old recordings without an explicit window keep following the focus.
            if "window" in step:
                focus(step["window"])
                desk.update()
            x("type","--delay","2","--",step["text"])
        time.sleep(.025)
        desk.update()
    texts={k:t.get("1.0","end-1c") for k,t in fields.items()}
    if any(len(v)>56000 for v in texts.values()):
        raise ValueError()
    screen=root/"screen.png"
    subprocess.run(["scrot","-o",str(screen)],check=True,timeout=4)
    print(json.dumps(dict(image=base64.b64encode(screen.read_bytes()).decode(),texts=texts)))
    desk.destroy()

if __name__=="__main__":
    run(json.load(sys.stdin),Path(sys.argv[1]))
