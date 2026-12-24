"""Synthetic B1 acceptance. Uses the real local encoder and offline skill lab, never the owner's DB."""
import asyncio
import os
from pathlib import Path
import tempfile
from .knowledge import assess,embed
from .learning import Learner
from .memory import Store,decode_vectors


def require(result):
    if not result:
        raise RuntimeError("Gedächtnisprüfung fehlgeschlagen")


async def test(base):
    store=Store(base)
    try:
        for record in ("Das Fahrrad steht in der Garage.","Die Katze schläft auf dem Sofa."):
            store.entry("Demo","fact",record)
        store.entry("Anderes Projekt","fact","Mein Fahrrad ist in der Werkstatt.")
        rows=store.needs_index()
        raw=await embed([row["body"] for row in rows],"passage")
        store.index(rows,raw)
        q="Where do I park my bicycle?"
        vec=await embed([q],"query")
        rank=decode_vectors(raw,3) @ decode_vectors(vec,1)[0]
        require(rank[0]>rank[1])
        semantic=store.search("Demo",q,vec)
        require(semantic and "Garage" in semantic[0]["body"])
        require(store.search("Demo","Garage")[0]["body"].startswith("Das Fahrrad"))
        require(len(store.search("Demo",""))==2)
        print("E5 auf CPU, mehrsprachiger Vergleich, FTS5 und Projekttrennung OK", flush=True)
        if os.getenv("B1_SKILLS_ENABLED","true")!="true":
            return
        learn=Learner(store)
        text="Vergleiche die Laufwerke SSD und HDD"
        answer="Beide Laufwerke eignen sich für unterschiedliche Anwendungen."
        item=store.record("Demo",text,answer,"typed")
        job=learn.trace("Demo",item,text,answer,"analysis",120)
        require(await learn.work(assess))
        first=learn.match("Demo",text)
        require(first and first["active"]==1)
        learn.feedback("Demo",job,-1,"Bitte als Tabelle")
        require(await learn.work(assess))
        second=learn.match("Demo",text)
        require(second and second["active"]==2 and "table" in second["plan"])
        trial=learn.trace("Demo",item,text,answer,"analysis",160,second)
        learn.feedback("Demo",trial,-1,"Kürzer")
        require(learn.match("Demo",text)["active"]==1)
        print("Isoliertes Skill-Labor, Versionen, Korrektur und Rücknahme OK",flush=True)
    finally:
        store.close()
    reopened=Store(base)
    try:
        require(Learner(reopened).match("Demo",text)["active"]==1)
        print("Wiederanlauf mit temporärer Datenbank OK",flush=True)
    finally:
        reopened.close()


if __name__=="__main__":
    with tempfile.TemporaryDirectory() as tmp:
        asyncio.run(test(Path(tmp)))
